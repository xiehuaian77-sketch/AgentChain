// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {AgentActionRegistry} from "../src/AgentActionRegistry.sol";

interface Vm {
    function startBroadcast() external;
    function stopBroadcast() external;
}

/// @notice Foundry deployment script for AgentActionRegistry (use --interactive or hardware signer).
contract DeployScript {
    Vm private constant vm =
        Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    function run() external returns (AgentActionRegistry deployed) {
        vm.startBroadcast();
        deployed = new AgentActionRegistry();
        vm.stopBroadcast();
    }
}
