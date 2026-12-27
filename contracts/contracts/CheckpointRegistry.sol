// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

/// @title KimBaktı - Kontrol noktası kaydı
/// @notice Tanıkların imzaladığı defter köklerini blokzincire yazar.
///
/// Neden? Tanıklar (Adım 5) silmeyi HEMEN yakalar, ama tanıkların kendi
/// kayıtları da bir gün kaybolabilir ya da tanıklar anlaşabilir. Bu sözleşme,
/// yeter sayıda tanığın onayladığı her kökü Ethereum'a yazar. Blokzincirdeki
/// kayıt herkese açıktır ve kimse tarafından silinemez.
///
/// Kurallar:
///   1. Sadece kayıtlı tanıklar onay (attest) verebilir.
///   2. Bir (boyut, kök) çifti `quorum` kadar farklı tanıktan onay alınca
///      "çapalanır" (anchored).
///   3. Defter sadece büyüyebilir: son çapalanandan küçük boyut reddedilir.
///   4. Aynı boyut için iki farklı kök onaylanırsa bu bir split-view
///      kanıtıdır: işlem reddedilmez, ConflictDetected olayı yayımlanır ki
///      kanıt blokzincirde kalıcı olarak dursun.
contract CheckpointRegistry {
    struct Anchor {
        uint64 size;        // Defterdeki kayıt sayısı
        bytes32 root;       // Merkle kökü (SHA-256, 32 bayt)
        uint64 anchoredAt;  // Çapalandığı blok zamanı
    }

    address public immutable owner;
    uint8 public immutable quorum;
    address[] private witnessList;
    mapping(address => bool) public isWitness;

    Anchor[] private anchors;

    // boyut => kök => tanık => onay verdi mi?
    mapping(uint64 => mapping(bytes32 => mapping(address => bool))) public attested;
    // boyut => kök => kaç tanık onayladı
    mapping(uint64 => mapping(bytes32 => uint8)) public attestationCount;
    // boyut => o boyut için ilk onaylanan kök (çelişki tespiti için)
    mapping(uint64 => bytes32) public firstRootForSize;

    event Attested(address indexed witness, uint64 indexed size, bytes32 root, uint8 count);
    event Anchored(uint256 indexed index, uint64 size, bytes32 root);
    event ConflictDetected(uint64 indexed size, bytes32 firstRoot, bytes32 otherRoot, address witness);

    error BadQuorum();
    error BadWitness(address witness);
    error NotWitness(address caller);
    error AlreadyAttested();
    error Rollback(uint64 latestSize, uint64 size);

    constructor(address[] memory witnesses_, uint8 quorum_) {
        if (quorum_ == 0 || quorum_ > witnesses_.length) revert BadQuorum();
        owner = msg.sender;
        quorum = quorum_;
        for (uint256 i = 0; i < witnesses_.length; i++) {
            address w = witnesses_[i];
            if (w == address(0) || isWitness[w]) revert BadWitness(w);
            isWitness[w] = true;
            witnessList.push(w);
        }
    }

    /// @notice Bir tanığın, defterin (size, root) kontrol noktasını onaylaması.
    function attest(uint64 size, bytes32 root) external {
        if (!isWitness[msg.sender]) revert NotWitness(msg.sender);
        uint64 latestSize = anchors.length == 0 ? 0 : anchors[anchors.length - 1].size;
        if (size < latestSize) revert Rollback(latestSize, size);
        if (attested[size][root][msg.sender]) revert AlreadyAttested();

        bytes32 first = firstRootForSize[size];
        if (first == bytes32(0)) {
            firstRootForSize[size] = root;
        } else if (first != root) {
            emit ConflictDetected(size, first, root, msg.sender);
        }

        attested[size][root][msg.sender] = true;
        uint8 count = ++attestationCount[size][root];
        emit Attested(msg.sender, size, root, count);

        if (count == quorum && size > latestSize) {
            anchors.push(Anchor(size, root, uint64(block.timestamp)));
            emit Anchored(anchors.length - 1, size, root);
        }
    }

    // --- Okuma fonksiyonları (gas harcamaz) ---------------------------------

    function anchorCount() external view returns (uint256) {
        return anchors.length;
    }

    function getAnchor(uint256 index) external view returns (Anchor memory) {
        return anchors[index];
    }

    function latest() external view returns (Anchor memory) {
        require(anchors.length > 0, "henuz capa yok");
        return anchors[anchors.length - 1];
    }

    function getWitnesses() external view returns (address[] memory) {
        return witnessList;
    }
}
