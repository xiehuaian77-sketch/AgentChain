import { createConfig, http, injected } from "wagmi";

import { DEFAULT_CHAIN, getConfiguredRpcUrl, SUPPORTED_CHAINS } from "@/lib/chains";

export const wagmiConfig = createConfig({
  chains: SUPPORTED_CHAINS,
  connectors: [
    injected({ target: "metaMask" }),
    injected(),
  ],
  multiInjectedProviderDiscovery: true,
  transports: {
    [DEFAULT_CHAIN.id]: http(getConfiguredRpcUrl()),
  },
  ssr: true,
});
