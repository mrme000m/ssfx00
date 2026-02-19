import { useBackendStatus } from '../hooks/useBackendStatus';
import { cn } from '../utils/cn';

export default function ConnectionStatus() {
  const { status, lastCheck } = useBackendStatus();

  const getStatusColor = () => {
    switch (status) {
      case 'online':
        return 'bg-green-500';
      case 'offline':
        return 'bg-red-500';
      case 'checking':
        return 'bg-yellow-500';
      default:
        return 'bg-gray-500';
    }
  };

  const getStatusText = () => {
    switch (status) {
      case 'online':
        return `Connected ${lastCheck?.latency ? `(${lastCheck.latency}ms)` : ''}`;
      case 'offline':
        return 'Backend Offline';
      case 'checking':
        return 'Checking...';
      default:
        return 'Unknown';
    }
  };

  return (
    <div className={cn(
      "flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors",
      status === 'online' ? 'bg-green-500/10 text-green-400' : 
      status === 'offline' ? 'bg-red-500/10 text-red-400' :
      'bg-yellow-500/10 text-yellow-400'
    )}>
      <span className={cn("w-2 h-2 rounded-full animate-pulse", getStatusColor())} />
      <span>{getStatusText()}</span>
    </div>
  );
}
