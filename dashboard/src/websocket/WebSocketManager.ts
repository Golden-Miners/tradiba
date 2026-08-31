export type WebSocketStatus =
  | 'disconnected'
  | 'connecting'
  | 'connected'
  | 'reconnecting'
  | 'error';

type EventCallback = (payload: unknown) => void;
type StatusCallback = (status: WebSocketStatus, detail?: string) => void;

class WebSocketManager {
  private ws: WebSocket | null = null;
  private readonly url: string;
  private reconnectAttempts = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private isIntentionalClose = false;
  private status: WebSocketStatus = 'disconnected';
  private subscriptions: Record<string, EventCallback[]> = {};
  private statusListeners: StatusCallback[] = [];

  constructor(url: string) {
    this.url = url;
  }

  getStatus(): WebSocketStatus {
    return this.status;
  }

  onStatusChange(callback: StatusCallback) {
    this.statusListeners.push(callback);
    callback(this.status);
    return () => {
      this.statusListeners = this.statusListeners.filter((listener) => listener !== callback);
    };
  }

  connect() {
    this.isIntentionalClose = false;

    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }

    this.setStatus(this.reconnectAttempts > 0 ? 'reconnecting' : 'connecting');

    const socket = new WebSocket(this.url);
    this.ws = socket;

    socket.onopen = () => {
      if (this.ws !== socket) return;
      this.reconnectAttempts = 0;
      this.setStatus('connected');
      socket.send(JSON.stringify({ type: 'hello', client: 'tradiba-dashboard' }));
    };

    socket.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data) as { type?: string; payload?: unknown };
        if (data.type === 'pong') return;
        if (data.type && this.subscriptions[data.type]) {
          this.subscriptions[data.type].forEach((callback) => callback(data.payload));
        }
      } catch (error) {
        console.error('WebSocket parse error:', error);
      }
    };

    socket.onclose = (event) => {
      if (this.ws !== socket) return;
      this.ws = null;

      if (this.isIntentionalClose) {
        this.setStatus('disconnected', 'Connection closed by client');
        return;
      }

      this.setStatus('reconnecting', `Connection closed (${event.code})`);
      this.attemptReconnect();
    };

    socket.onerror = () => {
      if (this.ws !== socket) return;
      this.setStatus('error', 'WebSocket connection failed');
    };
  }

  disconnect() {
    this.isIntentionalClose = true;
    this.reconnectAttempts = 0;

    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }

    const socket = this.ws;
    this.ws = null;
    socket?.close(1000, 'Client disconnected');
    this.setStatus('disconnected');
  }

  subscribe(eventType: string, callback: EventCallback) {
    if (!this.subscriptions[eventType]) {
      this.subscriptions[eventType] = [];
    }
    this.subscriptions[eventType].push(callback);

    return () => {
      this.subscriptions[eventType] = this.subscriptions[eventType].filter(
        (registered) => registered !== callback,
      );
    };
  }

  send(message: unknown) {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(message));
      return true;
    }
    return false;
  }

  private attemptReconnect() {
    if (this.isIntentionalClose || this.reconnectTimer) return;

    const maxReconnectAttempts = 20;
    if (this.reconnectAttempts >= maxReconnectAttempts) {
      this.setStatus('error', 'Maximum reconnect attempts reached');
      return;
    }

    this.reconnectAttempts += 1;
    const baseDelay = Math.min(1000 * 2 ** (this.reconnectAttempts - 1), 10000);
    const jitter = Math.floor(Math.random() * 500);
    const delay = baseDelay + jitter;

    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delay);
  }

  private setStatus(status: WebSocketStatus, detail?: string) {
    this.status = status;
    this.statusListeners.forEach((callback) => callback(status, detail));
  }
}

const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');
const WS_URL = API_URL.replace(/^http:/, 'ws:').replace(/^https:/, 'wss:') + '/ws';

export const wsManager = new WebSocketManager(WS_URL);
