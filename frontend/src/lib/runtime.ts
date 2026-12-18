import { BandKamraApiClient } from "./api";

type TokenProvider = () => Promise<string | null> | string | null;

let activeTokenProvider: TokenProvider = () => null;

export function setAuthTokenProvider(provider: TokenProvider): void {
  activeTokenProvider = provider;
}

export const apiClient = new BandKamraApiClient({
  getIdToken: () => activeTokenProvider(),
});