import protobuf from 'protobufjs/minimal';
import {
  CTraderDecodedMessage,
  CTraderMessageFrame,
  CTraderPayloadType,
  CTraderRequestContext,
} from './types';
import { CTraderProtocolError } from './errors';

const HEADER_MIN_BYTES = 6;

export interface ICTraderCodec {
  registerSchema(payloadType: CTraderPayloadType, schema: protobuf.Type): void;
  encodeFrame<T>(payloadType: CTraderPayloadType, payload: T, clientMsgId?: string): Uint8Array;
  decodeFrame(frameBytes: Uint8Array): CTraderDecodedMessage;
}

export class CTraderProtobufCodec implements ICTraderCodec {
  private readonly schemaRegistry = new Map<CTraderPayloadType, protobuf.Type>();

  registerSchema(payloadType: CTraderPayloadType, schema: protobuf.Type): void {
    this.schemaRegistry.set(payloadType, schema);
  }

  encodeFrame<T>(payloadType: CTraderPayloadType, payload: T, clientMsgId?: string): Uint8Array {
    const schema = this.schemaRegistry.get(payloadType);
    if (!schema) {
      throw new CTraderProtocolError(`No protobuf schema registered for payload type ${payloadType}`);
    }

    const verificationError = schema.verify(payload as Record<string, unknown>);
    if (verificationError) {
      throw new CTraderProtocolError(
        `Payload verification failed for payload type ${payloadType}: ${verificationError}`,
      );
    }

    const encodedPayload = schema.encode(schema.create(payload as Record<string, unknown>)).finish();

    const msgIdBytes = clientMsgId ? new TextEncoder().encode(clientMsgId) : new Uint8Array();
    if (msgIdBytes.length > 65535) {
      throw new CTraderProtocolError('clientMsgId exceeds supported size (65535 bytes)');
    }

    const out = new Uint8Array(HEADER_MIN_BYTES + msgIdBytes.length + encodedPayload.length);
    const view = new DataView(out.buffer, out.byteOffset, out.byteLength);

    view.setUint32(0, payloadType);
    view.setUint16(4, msgIdBytes.length);
    out.set(msgIdBytes, HEADER_MIN_BYTES);
    out.set(encodedPayload, HEADER_MIN_BYTES + msgIdBytes.length);

    return out;
  }

  decodeFrame(frameBytes: Uint8Array): CTraderDecodedMessage {
    if (frameBytes.length < HEADER_MIN_BYTES) {
      throw new CTraderProtocolError(`Invalid frame: expected at least ${HEADER_MIN_BYTES} bytes`);
    }

    const view = new DataView(frameBytes.buffer, frameBytes.byteOffset, frameBytes.byteLength);
    const payloadType = view.getUint32(0) as CTraderPayloadType;
    const msgIdLength = view.getUint16(4);

    if (frameBytes.length < HEADER_MIN_BYTES + msgIdLength) {
      throw new CTraderProtocolError('Invalid frame: header indicates oversized clientMsgId length');
    }

    const msgIdBytes = frameBytes.slice(HEADER_MIN_BYTES, HEADER_MIN_BYTES + msgIdLength);
    const payloadBytes = frameBytes.slice(HEADER_MIN_BYTES + msgIdLength);

    const schema = this.schemaRegistry.get(payloadType);
    if (!schema) {
      throw new CTraderProtocolError(`No protobuf schema registered for payload type ${payloadType}`);
    }

    let decoded: unknown;
    try {
      decoded = schema.toObject(schema.decode(payloadBytes), {
        longs: String,
        enums: String,
        defaults: true,
      });
    } catch (error) {
      throw new CTraderProtocolError(`Failed to decode protobuf payload for ${payloadType}`, error);
    }

    return {
      payloadType,
      clientMsgId: msgIdLength ? new TextDecoder().decode(msgIdBytes) : undefined,
      payload: decoded,
    };
  }
}

export type TypedHandler<T> = (msg: CTraderDecodedMessage<T>) => void;

interface PendingRequest {
  resolve: (value: CTraderDecodedMessage) => void;
  reject: (reason?: unknown) => void;
  timeoutRef: ReturnType<typeof setTimeout>;
  expectedPayloadTypes: Set<CTraderPayloadType>;
}

export interface DispatchTransport {
  sendBinary(payload: Uint8Array): Promise<void>;
  subscribeBinary(onMessage: (payload: Uint8Array) => void): () => void;
}

export class CTraderMessageDispatcher {
  private readonly handlers = new Map<CTraderPayloadType, Set<TypedHandler<unknown>>>();
  private readonly pendingByMsgId = new Map<string, PendingRequest>();
  private transportUnsubscribe?: () => void;
  private msgCounter = 0;

  constructor(private readonly codec: ICTraderCodec) {}

  attachTransport(transport: DispatchTransport): void {
    this.transportUnsubscribe?.();
    this.transportUnsubscribe = transport.subscribeBinary((payload) => {
      const decoded = this.codec.decodeFrame(payload);
      this.dispatchDecoded(decoded);
    });
  }

  detachTransport(): void {
    this.transportUnsubscribe?.();
    this.transportUnsubscribe = undefined;
  }

  on<T>(payloadType: CTraderPayloadType, handler: TypedHandler<T>): () => void {
    const bucket = this.handlers.get(payloadType) ?? new Set<TypedHandler<unknown>>();
    bucket.add(handler as TypedHandler<unknown>);
    this.handlers.set(payloadType, bucket);
    return () => {
      this.handlers.get(payloadType)?.delete(handler as TypedHandler<unknown>);
    };
  }

  async send<TReq>(
    transport: DispatchTransport,
    payloadType: CTraderPayloadType,
    payload: TReq,
    context: CTraderRequestContext,
  ): Promise<void> {
    const clientMsgId = this.nextClientMsgId(context);
    const frame = this.codec.encodeFrame(payloadType, payload, clientMsgId);
    await transport.sendBinary(frame);
  }

  async sendAndWait<TReq>(
    transport: DispatchTransport,
    payloadType: CTraderPayloadType,
    payload: TReq,
    expectedPayloadTypes: CTraderPayloadType[],
    context: CTraderRequestContext,
    timeoutMs = 15000,
  ): Promise<CTraderDecodedMessage> {
    const clientMsgId = this.nextClientMsgId(context);
    const frame = this.codec.encodeFrame(payloadType, payload, clientMsgId);

    const promise = new Promise<CTraderDecodedMessage>((resolve, reject) => {
      const timeoutRef = setTimeout(() => {
        this.pendingByMsgId.delete(clientMsgId);
        reject(new CTraderProtocolError(`Timed out waiting for response to ${context.requestName}`));
      }, timeoutMs);

      this.pendingByMsgId.set(clientMsgId, {
        resolve,
        reject,
        timeoutRef,
        expectedPayloadTypes: new Set(expectedPayloadTypes),
      });
    });

    await transport.sendBinary(frame);
    return promise;
  }

  private dispatchDecoded(decoded: CTraderDecodedMessage): void {
    if (decoded.clientMsgId) {
      const pending = this.pendingByMsgId.get(decoded.clientMsgId);
      if (pending && pending.expectedPayloadTypes.has(decoded.payloadType)) {
        clearTimeout(pending.timeoutRef);
        this.pendingByMsgId.delete(decoded.clientMsgId);
        pending.resolve(decoded);
      }
    }

    const handlers = this.handlers.get(decoded.payloadType);
    handlers?.forEach((handler) => {
      handler(decoded);
    });
  }

  private nextClientMsgId(context: CTraderRequestContext): string {
    this.msgCounter += 1;
    const prefix = context.idempotencyKey ?? `${context.accountId}`;
    return `${prefix}-${Date.now()}-${this.msgCounter}`;
  }
}

export function toFrameBytes(frame: CTraderMessageFrame): Uint8Array {
  const msgIdBytes = frame.clientMsgId ? new TextEncoder().encode(frame.clientMsgId) : new Uint8Array();
  const out = new Uint8Array(HEADER_MIN_BYTES + msgIdBytes.length + frame.payload.length);
  const view = new DataView(out.buffer, out.byteOffset, out.byteLength);

  view.setUint32(0, frame.payloadType);
  view.setUint16(4, msgIdBytes.length);
  out.set(msgIdBytes, HEADER_MIN_BYTES);
  out.set(frame.payload, HEADER_MIN_BYTES + msgIdBytes.length);

  return out;
}
