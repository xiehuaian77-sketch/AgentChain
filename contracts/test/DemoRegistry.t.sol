// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {DemoRegistry} from "../src/DemoRegistry.sol";

interface Vm {
    function prank(address msgSender) external;
    function warp(uint256 newTimestamp) external;
    function deal(address account, uint256 newBalance) external;
    function expectRevert(bytes4 selector) external;
    function expectRevert(bytes calldata revertData) external;
    function expectEmit(bool checkTopic1, bool checkTopic2, bool checkTopic3, bool checkData) external;
}

contract DemoRegistryTest {
    Vm private constant vm =
        Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    DemoRegistry private registry;
    address private alice = address(0xA11CE);
    address private bob = address(0xB0B);

    event NoteRegistered(
        bytes32 indexed noteHash,
        address indexed creator,
        uint256 createdAt
    );

    function setUp() public {
        registry = new DemoRegistry();
    }

    // 1. 正常注册 & 5. 查询结果
    function testRegisterNoteAndQueryResult() public {
        bytes32 noteHash = keccak256("AgentChain Phase 6 demo note");
        vm.warp(1_765_000_000);
        vm.prank(alice);
        registry.registerNote(noteHash);

        (address creator, uint256 createdAt, bool exists) = registry.getNote(noteHash);
        require(exists, "record should exist");
        require(creator == alice, "creator must equal msg.sender");
        require(createdAt == 1_765_000_000, "timestamp mismatch");
        require(registry.isRegistered(noteHash), "isRegistered should be true");
        require(registry.getCreatorNoteCount(alice) == 1, "creator count mismatch");

        // Querying an unregistered hash returns empty defaults
        (address emptyCreator, uint256 emptyTs, bool emptyExists) =
            registry.getNote(keccak256("non-existent"));
        require(!emptyExists && emptyCreator == address(0) && emptyTs == 0, "unregistered must be empty");
    }

    // 2. 重复注册处理
    function testDuplicateRegistrationReverts() public {
        bytes32 noteHash = keccak256("duplicate-check");
        vm.prank(alice);
        registry.registerNote(noteHash);

        vm.prank(alice);
        vm.expectRevert(
            abi.encodeWithSelector(DemoRegistry.NoteAlreadyRegistered.selector, noteHash)
        );
        registry.registerNote(noteHash);
    }

    // 3. 无效参数（零哈希拒绝）
    function testZeroHashReverts() public {
        vm.prank(alice);
        vm.expectRevert(DemoRegistry.EmptyNoteHash.selector);
        registry.registerNote(bytes32(0));
    }

    // 4. 事件触发验证
    function testEmitsNoteRegisteredEvent() public {
        bytes32 noteHash = keccak256("event-check");
        uint256 expectedTs = 1_765_000_123;
        vm.warp(expectedTs);

        vm.expectEmit(true, true, false, true);
        emit NoteRegistered(noteHash, alice, expectedTs);

        vm.prank(alice);
        registry.registerNote(noteHash);
    }

    // 6. 权限边界：其他用户无法覆盖已注册记录，且合约拒绝直接转入 ETH（无托管）
    function testPermissionBoundaryAndNoCustody() public {
        bytes32 noteHash = keccak256("alice-immutable-note");
        vm.warp(1_765_000_500);
        vm.prank(alice);
        registry.registerNote(noteHash);

        // Bob cannot overwrite Alice's registered record
        vm.prank(bob);
        vm.expectRevert(
            abi.encodeWithSelector(DemoRegistry.NoteAlreadyRegistered.selector, noteHash)
        );
        registry.registerNote(noteHash);

        // Creator attribution remains strictly Alice
        (address creator, uint256 createdAt, bool exists) = registry.getNote(noteHash);
        require(exists && creator == alice && createdAt == 1_765_000_500, "immutable record altered");
        require(registry.getCreatorNoteCount(bob) == 0, "bob count must stay 0");

        // Direct ETH transfer rejected (non-custodial invariant)
        vm.deal(bob, 1 ether);
        vm.prank(bob);
        (bool ok, ) = address(registry).call{value: 0.01 ether}("");
        require(!ok, "direct ETH transfer must be rejected");
        require(address(registry).balance == 0, "contract must never hold ETH");
    }
}
