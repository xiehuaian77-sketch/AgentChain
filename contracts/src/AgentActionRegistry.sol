// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

/// @title AgentActionRegistry
/// @notice Minimal non-custodial MVP contract for AgentChain verifiable on-chain memos
///         and atomic memo-attached ETH transfers on Ethereum Sepolia.
contract AgentActionRegistry {
    struct NoteRecord {
        address author;
        string note;
        uint256 timestamp;
    }

    uint256 private constant _NOT_ENTERED = 1;
    uint256 private constant _ENTERED = 2;
    uint256 private _status = _NOT_ENTERED;

    uint256 public constant MAX_TEXT_BYTES = 256;

    mapping(bytes32 => NoteRecord) private _notes;
    mapping(address => uint256) private _userActionCount;

    event NoteRecorded(
        bytes32 indexed taskId,
        address indexed author,
        string note,
        uint256 timestamp
    );

    event MemoTransferExecuted(
        bytes32 indexed taskId,
        address indexed sender,
        address indexed recipient,
        uint256 amountWei,
        string memo,
        uint256 timestamp
    );

    error EmptyText();
    error TextTooLong(uint256 length, uint256 maxLength);
    error ZeroAddressRecipient();
    error ZeroTransferValue();
    error ReentrancyBlocked();
    error TransferFailed();
    error DirectEthRejected();

    modifier nonReentrant() {
        if (_status == _ENTERED) revert ReentrancyBlocked();
        _status = _ENTERED;
        _;
        _status = _NOT_ENTERED;
    }

    /// @notice Record an immutable on-chain note linked to an AgentChain taskId.
    function recordNote(bytes32 taskId, string calldata note) external {
        uint256 len = bytes(note).length;
        if (len == 0) revert EmptyText();
        if (len > MAX_TEXT_BYTES) revert TextTooLong(len, MAX_TEXT_BYTES);

        _notes[taskId] = NoteRecord({
            author: msg.sender,
            note: note,
            timestamp: block.timestamp
        });
        unchecked {
            _userActionCount[msg.sender] += 1;
        }

        emit NoteRecorded(taskId, msg.sender, note, block.timestamp);
    }

    /// @notice Non-custodial atomic ETH transfer with an on-chain task memo.
    ///         Forwards 100% of msg.value to recipient in the same transaction.
    function transferWithMemo(
        address payable recipient,
        bytes32 taskId,
        string calldata memo
    ) external payable nonReentrant {
        if (recipient == address(0)) revert ZeroAddressRecipient();
        if (msg.value == 0) revert ZeroTransferValue();
        uint256 len = bytes(memo).length;
        if (len > MAX_TEXT_BYTES) revert TextTooLong(len, MAX_TEXT_BYTES);

        unchecked {
            _userActionCount[msg.sender] += 1;
        }

        emit MemoTransferExecuted(
            taskId,
            msg.sender,
            recipient,
            msg.value,
            memo,
            block.timestamp
        );

        (bool ok, ) = recipient.call{value: msg.value}("");
        if (!ok) revert TransferFailed();
    }

    function getNote(bytes32 taskId)
        external
        view
        returns (address author, string memory note, uint256 timestamp)
    {
        NoteRecord storage rec = _notes[taskId];
        return (rec.author, rec.note, rec.timestamp);
    }

    function getUserActionCount(address user) external view returns (uint256) {
        return _userActionCount[user];
    }

    receive() external payable {
        revert DirectEthRejected();
    }

    fallback() external payable {
        revert DirectEthRejected();
    }
}
