// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {AgentActionRegistry} from "../src/AgentActionRegistry.sol";

interface Vm {
    function deal(address account, uint256 newBalance) external;
    function prank(address msgSender) external;
    function expectRevert(bytes4 selector) external;
}

contract AgentActionRegistryTest {
    Vm private constant vm =
        Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    AgentActionRegistry private registry;
    address private alice = address(0xA11CE);
    address payable private bob = payable(address(0xB0B));

    function setUp() public {
        registry = new AgentActionRegistry();
    }

    function testRecordNote() public {
        bytes32 taskId = keccak256("task-1");
        vm.prank(alice);
        registry.recordNote(taskId, "AgentChain Phase 2 test");

        (address author, string memory note, uint256 ts) = registry.getNote(taskId);
        require(author == alice, "author mismatch");
        require(keccak256(bytes(note)) == keccak256("AgentChain Phase 2 test"), "note mismatch");
        require(ts > 0, "timestamp should be set");
        require(registry.getUserActionCount(alice) == 1, "action count mismatch");
    }

    function testTransferWithMemoForwardsAllEth() public {
        bytes32 taskId = keccak256("task-2");
        vm.deal(alice, 1 ether);
        uint256 beforeBob = bob.balance;

        vm.prank(alice);
        registry.transferWithMemo{value: 0.01 ether}(bob, taskId, "Sepolia demo");

        require(bob.balance == beforeBob + 0.01 ether, "recipient did not receive ETH");
        require(address(registry).balance == 0, "contract must not retain ETH");
        require(registry.getUserActionCount(alice) == 1, "action count mismatch");
    }

    function testRejectsZeroRecipient() public {
        vm.deal(alice, 1 ether);
        vm.prank(alice);
        vm.expectRevert(AgentActionRegistry.ZeroAddressRecipient.selector);
        registry.transferWithMemo{value: 0.01 ether}(payable(address(0)), keccak256("t"), "m");
    }
}
