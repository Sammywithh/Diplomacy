import type {
  ClaimVictoryResponse,
  CreateGameRequest,
  CreateGameResponse,
  GameStateSnapshot,
  JoinGameRequest,
  JoinGameResponse,
  PowerLegalOrders,
  PowerName,
  PresetListResponse,
  ReplayTurnResponse,
  StartGameResponse,
  SubmitOrdersRequest,
  SubmitOrdersResponse,
  TurnSummary,
  WsClientEvent,
  WsServerEvent,
  WsStateSyncEvent,
} from "../types/contracts";

export interface StoredSession {
  game_id: string;
  join_code: string;
  player_id: string;
  player_token: string;
  player_name: string;
}

export interface ReadyResponse {
  player_id: string;
  is_ready: boolean;
  phase_resolved: boolean;
  state: GameStateSnapshot;
}

export type WsConnectionStatus =
  | "connecting"
  | "open"
  | "reconnecting"
  | "closed";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

const SESSION_PREFIX = "diplomacy.session.";
const LAST_GAME_KEY = "diplomacy.last_game_id";

export function saveSession(session: StoredSession): void {
  try {
    localStorage.setItem(
      `${SESSION_PREFIX}${session.game_id}`,
      JSON.stringify(session)
    );
    localStorage.setItem(LAST_GAME_KEY, session.game_id);
  } catch {
    // Ignore storage quota errors in restricted environments.
  }
}

export function loadSession(gameId: string): StoredSession | null {
  try {
    const raw = localStorage.getItem(`${SESSION_PREFIX}${gameId}`);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredSession>;
    if (
      typeof parsed.game_id === "string" &&
      typeof parsed.player_id === "string" &&
      typeof parsed.player_token === "string"
    ) {
      return {
        game_id: parsed.game_id,
        join_code: typeof parsed.join_code === "string" ? parsed.join_code : "",
        player_id: parsed.player_id,
        player_token: parsed.player_token,
        player_name:
          typeof parsed.player_name === "string" ? parsed.player_name : "",
      };
    }
    return null;
  } catch {
    return null;
  }
}

export function loadLastSession(): StoredSession | null {
  try {
    const lastId = localStorage.getItem(LAST_GAME_KEY);
    if (!lastId) return null;
    return loadSession(lastId);
  } catch {
    return null;
  }
}

export function clearSession(gameId?: string): void {
  try {
    if (gameId) {
      localStorage.removeItem(`${SESSION_PREFIX}${gameId}`);
      if (localStorage.getItem(LAST_GAME_KEY) === gameId) {
        localStorage.removeItem(LAST_GAME_KEY);
      }
    } else {
      const lastId = localStorage.getItem(LAST_GAME_KEY);
      if (lastId) {
        localStorage.removeItem(`${SESSION_PREFIX}${lastId}`);
      }
      localStorage.removeItem(LAST_GAME_KEY);
    }
  } catch {
    // Ignore storage errors.
  }
}

export class DiplomacyApiClient {
  private readonly baseUrl: string;

  constructor(baseUrl = "/api") {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
  }

  private async request<T>(
    path: string,
    options: RequestInit = {},
    token?: string
  ): Promise<T> {
    const headers = new Headers(options.headers);
    if (options.body !== undefined && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }

    let response: Response;
    try {
      response = await fetch(`${this.baseUrl}${path}`, {
        ...options,
        headers,
      });
    } catch (err) {
      throw new ApiError(
        0,
        err instanceof Error
          ? `Netzwerkfehler: ${err.message}`
          : "Netzwerkfehler beim Verbinden mit dem Server"
      );
    }

    const contentType = response.headers.get("content-type") ?? "";
    const isJson = contentType.includes("application/json");
    const payload = isJson ? await response.json().catch(() => null) : null;

    if (!response.ok) {
      let message = `HTTP ${response.status}`;
      if (payload && typeof payload === "object") {
        const record = payload as Record<string, unknown>;
        if (typeof record.detail === "string") {
          message = record.detail;
        } else if (typeof record.message === "string") {
          message = record.message;
        }
      }
      throw new ApiError(response.status, message, payload);
    }

    return payload as T;
  }

  createGame(req: CreateGameRequest): Promise<CreateGameResponse> {
    return this.request<CreateGameResponse>("/games", {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  joinGame(req: JoinGameRequest): Promise<JoinGameResponse> {
    return this.request<JoinGameResponse>("/games/join", {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  getGame(gameId: string): Promise<GameStateSnapshot> {
    return this.request<GameStateSnapshot>(
      `/games/${encodeURIComponent(gameId)}`
    );
  }

  getSync(gameId: string, token: string): Promise<WsStateSyncEvent> {
    return this.request<WsStateSyncEvent>(
      `/games/${encodeURIComponent(gameId)}/sync`,
      { method: "GET" },
      token
    );
  }

  async getSyncWithMeta(
    gameId: string,
    token: string
  ): Promise<{ sync: WsStateSyncEvent; playerId: string | null }> {
    const headers = new Headers();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }

    let response: Response;
    try {
      response = await fetch(
        `${this.baseUrl}/games/${encodeURIComponent(gameId)}/sync`,
        { method: "GET", headers }
      );
    } catch (err) {
      throw new ApiError(
        0,
        err instanceof Error
          ? `Netzwerkfehler: ${err.message}`
          : "Netzwerkfehler beim Verbinden mit dem Server"
      );
    }

    const contentType = response.headers.get("content-type") ?? "";
    const isJson = contentType.includes("application/json");
    const payload = isJson ? await response.json().catch(() => null) : null;

    if (!response.ok) {
      let message = `HTTP ${response.status}`;
      if (payload && typeof payload === "object") {
        const record = payload as Record<string, unknown>;
        if (typeof record.detail === "string") {
          message = record.detail;
        } else if (typeof record.message === "string") {
          message = record.message;
        }
      }
      throw new ApiError(response.status, message, payload);
    }

    return {
      sync: payload as WsStateSyncEvent,
      playerId: response.headers.get("X-Player-Id"),
    };
  }

  getLegalOrders(
    gameId: string,
    token: string
  ): Promise<Partial<Record<PowerName, PowerLegalOrders>>> {
    return this.request<Partial<Record<PowerName, PowerLegalOrders>>>(
      `/games/${encodeURIComponent(gameId)}/legal-orders`,
      { method: "GET" },
      token
    );
  }

  startGame(gameId: string, token: string): Promise<StartGameResponse> {
    return this.request<StartGameResponse>(
      `/games/${encodeURIComponent(gameId)}/start`,
      { method: "POST" },
      token
    );
  }

  claimVictory(gameId: string, token: string): Promise<ClaimVictoryResponse> {
    return this.request<ClaimVictoryResponse>(
      `/games/${encodeURIComponent(gameId)}/claim-victory`,
      { method: "POST" },
      token
    );
  }

  submitOrders(
    gameId: string,
    token: string,
    req: SubmitOrdersRequest
  ): Promise<SubmitOrdersResponse> {
    return this.request<SubmitOrdersResponse>(
      `/games/${encodeURIComponent(gameId)}/orders`,
      {
        method: "POST",
        body: JSON.stringify(req),
      },
      token
    );
  }

  toggleReady(
    gameId: string,
    token: string,
    isReady?: boolean
  ): Promise<ReadyResponse> {
    const body =
      typeof isReady === "boolean"
        ? JSON.stringify({ is_ready: isReady })
        : undefined;
    return this.request<ReadyResponse>(
      `/games/${encodeURIComponent(gameId)}/ready`,
      {
        method: "POST",
        body,
      },
      token
    );
  }

  getPresets(
    gameId: string,
    power?: PowerName,
    token?: string
  ): Promise<PresetListResponse> {
    const qs = power ? `?power=${encodeURIComponent(power)}` : "";
    return this.request<PresetListResponse>(
      `/games/${encodeURIComponent(gameId)}/presets${qs}`,
      { method: "GET" },
      token
    );
  }

  getTurns(gameId: string, token?: string): Promise<TurnSummary[]> {
    return this.request<TurnSummary[]>(
      `/games/${encodeURIComponent(gameId)}/turns`,
      { method: "GET" },
      token
    );
  }

  getReplayTurn(
    gameId: string,
    turnNumber: number,
    token?: string
  ): Promise<ReplayTurnResponse> {
    return this.request<ReplayTurnResponse>(
      `/games/${encodeURIComponent(gameId)}/turns/${encodeURIComponent(
        String(turnNumber)
      )}`,
      { method: "GET" },
      token
    );
  }
}

export const apiClient = new DiplomacyApiClient("/api");

export interface WsClientCallbacks {
  onEvent: (event: WsServerEvent) => void;
  onStatusChange?: (status: WsConnectionStatus) => void;
}

export class DiplomacyWsClient {
  private readonly gameId: string;
  private readonly token: string;
  private readonly callbacks: WsClientCallbacks;
  private readonly baseWsUrl: string;

  private ws: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private pingTimer: number | null = null;
  private attempt = 0;
  private closedByClient = false;

  constructor(
    gameId: string,
    token: string,
    callbacks: WsClientCallbacks,
    baseWsUrl?: string
  ) {
    this.gameId = gameId;
    this.token = token;
    this.callbacks = callbacks;
    if (baseWsUrl) {
      this.baseWsUrl = baseWsUrl.replace(/\/+$/, "");
    } else {
      const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      this.baseWsUrl = `${protocol}//${window.location.host}/ws`;
    }
  }

  connect(): void {
    this.closedByClient = false;
    this.openSocket(false);
  }

  disconnect(): void {
    this.closedByClient = true;
    this.clearTimers();
    if (this.ws) {
      this.ws.onopen = null;
      this.ws.onmessage = null;
      this.ws.onerror = null;
      this.ws.onclose = null;
      this.ws.close(1000, "client_disconnect");
      this.ws = null;
    }
    this.callbacks.onStatusChange?.("closed");
  }

  send(event: WsClientEvent): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(event));
    }
  }

  ping(): void {
    this.send({ type: "ping" });
  }

  requestSync(): void {
    this.send({ type: "request_sync" });
  }

  private clearTimers(): void {
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.pingTimer !== null) {
      window.clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
  }

  private openSocket(isReconnect: boolean): void {
    this.clearTimers();
    this.callbacks.onStatusChange?.(isReconnect ? "reconnecting" : "connecting");

    const url = `${this.baseWsUrl}/games/${encodeURIComponent(this.gameId)}`;

    let socket: WebSocket;
    try {
      socket = new WebSocket(url);
    } catch {
      this.scheduleReconnect();
      return;
    }

    this.ws = socket;

    socket.onopen = () => {
      if (this.closedByClient) {
        socket.close();
        return;
      }
      this.attempt = 0;
      this.callbacks.onStatusChange?.("open");
      this.send({ type: "auth", token: this.token });
      this.pingTimer = window.setInterval(() => {
        this.ping();
      }, 25000);
    };

    socket.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(String(msg.data)) as WsServerEvent;
        if (parsed && typeof parsed.type === "string") {
          this.callbacks.onEvent(parsed);
        }
      } catch {
        // Ignore malformed payloads.
      }
    };

    socket.onerror = () => {
      // onclose handles reconnect.
    };

    socket.onclose = (ev) => {
      if (this.pingTimer !== null) {
        window.clearInterval(this.pingTimer);
        this.pingTimer = null;
      }
      this.ws = null;
      if (this.closedByClient || ev.code === 1008 || ev.code === 4401) {
        this.callbacks.onStatusChange?.("closed");
        return;
      }
      this.scheduleReconnect();
    };
  }

  private scheduleReconnect(): void {
    if (this.closedByClient) return;
    const baseDelay = Math.min(15000, 500 * Math.pow(2, this.attempt));
    const jitter = Math.floor(Math.random() * 250);
    this.attempt += 1;
    this.callbacks.onStatusChange?.("reconnecting");
    this.reconnectTimer = window.setTimeout(() => {
      this.openSocket(true);
    }, baseDelay + jitter);
  }
}
