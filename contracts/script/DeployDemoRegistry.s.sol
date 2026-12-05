// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {DemoRegistry} from "../src/DemoRegistry.sol";

interface Vm {
    function startBroadcast() external;
    function stopBroadcast() external;
}

/// @notice Foundry deployment script for DemoRegistry on Base Sepolia (chain_id=84532).
///         Run with `--interactive` or hardware/keystore signer; NEVER embed private keys in code.
contract DeployDemoRegistryScript {
    Vm private constant vm =
        Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    function run() external returns (DemoRegistry deployed) {
        vm.startBroadcast();
        deployed = new DemoRegistry();
        vm.stopBroadcast();
    }
}
