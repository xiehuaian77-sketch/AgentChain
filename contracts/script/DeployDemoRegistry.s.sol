// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {DemoRegistry} from "../src/DemoRegistry.sol";

interface Vm {
    function startBroadcast() external;
    function stopBroadcast() external;
}

/// @notice Foundry deployment script strictly locked to Base Sepolia (chain_id = 84532).
///         Run with `--account <keystore>` or `--interactive`; NEVER embed private keys in code.
contract DeployDemoRegistryScript {
    uint256 public constant BASE_SEPOLIA_CHAIN_ID = 84532;

    error UnsupportedChainId(uint256 actualChainId, uint256 expectedChainId);

    Vm private constant vm =
        Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    function run() external returns (DemoRegistry deployed) {
        if (block.chainid != BASE_SEPOLIA_CHAIN_ID) {
            revert UnsupportedChainId(block.chainid, BASE_SEPOLIA_CHAIN_ID);
        }

        vm.startBroadcast();
        deployed = new DemoRegistry();
        vm.stopBroadcast();
    }
}
