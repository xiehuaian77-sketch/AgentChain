// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

/// @title DemoRegistry
/// @notice Minimal non-custodial on-chain note hash registry for AgentChain Phase 6.
///         Stores ONLY bytes32 content hashes (never raw user text), creator address,
///         and block timestamp. Rejects ETH custody and duplicate overwrites.
contract DemoRegistry {
    struct NoteEntry {
        address creator;
        uint256 createdAt;
        bool exists;
    }

    mapping(bytes32 => NoteEntry) private _records;
    mapping(address => uint256) private _creatorCount;

    event NoteRegistered(
        bytes32 indexed noteHash,
        address indexed creator,
        uint256 createdAt
    );

    error EmptyNoteHash();
    error NoteAlreadyRegistered(bytes32 noteHash);
    error DirectEthRejected();

    /// @notice Register a unique bytes32 content hash attributed to msg.sender.
    /// @param noteHash Keccak256 or SHA-256 content hash (must be non-zero).
    function registerNote(bytes32 noteHash) external {
        if (noteHash == bytes32(0)) {
            revert EmptyNoteHash();
        }
        if (_records[noteHash].exists) {
            revert NoteAlreadyRegistered(noteHash);
        }

        _records[noteHash] = NoteEntry({
            creator: msg.sender,
            createdAt: block.timestamp,
            exists: true
        });
        unchecked {
            _creatorCount[msg.sender] += 1;
        }

        emit NoteRegistered(noteHash, msg.sender, block.timestamp);
    }

    /// @notice Query a registered note record by its content hash.
    function getNote(bytes32 noteHash)
        external
        view
        returns (address creator, uint256 createdAt, bool exists)
    {
        NoteEntry storage entry = _records[noteHash];
        return (entry.creator, entry.createdAt, entry.exists);
    }

    /// @notice Check whether a noteHash has already been registered.
    function isRegistered(bytes32 noteHash) external view returns (bool) {
        return _records[noteHash].exists;
    }

    /// @notice Return total number of unique notes registered by a creator address.
    function getCreatorNoteCount(address creator) external view returns (uint256) {
        return _creatorCount[creator];
    }

    receive() external payable {
        revert DirectEthRejected();
    }

    fallback() external payable {
        revert DirectEthRejected();
    }
}
