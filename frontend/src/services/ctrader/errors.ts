export class CTraderError extends Error {
  readonly code: string;
  readonly causeError?: unknown;

  constructor(message: string, code: string, causeError?: unknown) {
    super(message);
    this.name = 'CTraderError';
    this.code = code;
    this.causeError = causeError;
  }
}

export class CTraderRateLimitError extends CTraderError {
  readonly retryAfterMs: number;

  constructor(message: string, retryAfterMs: number) {
    super(message, 'RATE_LIMITED');
    this.name = 'CTraderRateLimitError';
    this.retryAfterMs = retryAfterMs;
  }
}

export class CTraderConnectionError extends CTraderError {
  constructor(message: string, causeError?: unknown) {
    super(message, 'CONNECTION', causeError);
    this.name = 'CTraderConnectionError';
  }
}

export class CTraderProtocolError extends CTraderError {
  constructor(message: string, causeError?: unknown) {
    super(message, 'PROTOCOL', causeError);
    this.name = 'CTraderProtocolError';
  }
}

export class CTraderRequestTimeoutError extends CTraderError {
  constructor(message: string) {
    super(message, 'REQUEST_TIMEOUT');
    this.name = 'CTraderRequestTimeoutError';
  }
}
