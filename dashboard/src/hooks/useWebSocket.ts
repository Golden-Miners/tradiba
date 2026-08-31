import { useEffect, useState } from 'react';
import { wsManager, type WebSocketStatus } from '../websocket/WebSocketManager';
import { useAuthStore } from '../stores/authStore';

export const useWebSocket = () => {
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const [status, setStatus] = useState<WebSocketStatus>(wsManager.getStatus());

  useEffect(() => {
    const unsubscribeStatus = wsManager.onStatusChange((nextStatus) => {
      setStatus(nextStatus);
    });

    if (isAuthenticated) {
      wsManager.connect();
    } else {
      wsManager.disconnect();
    }

    return () => {
      unsubscribeStatus();
    };
  }, [isAuthenticated]);

  return {
    manager: wsManager,
    status,
    connected: status === 'connected',
  };
};
