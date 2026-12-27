// KimBaktı - Adım 6: akıllı sözleşme testleri
// Çalıştırma:  npx hardhat test
const { expect } = require("chai");
const { ethers } = require("hardhat");

const ROOT_A = "0x" + "aa".repeat(32);
const ROOT_B = "0x" + "bb".repeat(32);
const ROOT_C = "0x" + "cc".repeat(32);

describe("CheckpointRegistry", function () {
  let registry, owner, w1, w2, w3, outsider;

  beforeEach(async function () {
    [owner, w1, w2, w3, outsider] = await ethers.getSigners();
    const F = await ethers.getContractFactory("CheckpointRegistry");
    registry = await F.deploy([w1.address, w2.address, w3.address], 2); // 3'te 2
  });

  it("tanıklar ve eşik doğru kaydediliyor", async function () {
    expect(await registry.quorum()).to.equal(2);
    expect(await registry.getWitnesses()).to.deep.equal([w1.address, w2.address, w3.address]);
  });

  it("tanık olmayan onay veremez", async function () {
    await expect(registry.connect(outsider).attest(100, ROOT_A))
      .to.be.revertedWithCustomError(registry, "NotWitness");
  });

  it("tek tanık yetmez, ikinci tanıkla çapalanır", async function () {
    await registry.connect(w1).attest(100, ROOT_A);
    expect(await registry.anchorCount()).to.equal(0);
    await expect(registry.connect(w2).attest(100, ROOT_A))
      .to.emit(registry, "Anchored").withArgs(0, 100, ROOT_A);
    const a = await registry.latest();
    expect(a.size).to.equal(100);
    expect(a.root).to.equal(ROOT_A);
  });

  it("aynı tanık aynı kökü iki kez onaylayamaz", async function () {
    await registry.connect(w1).attest(100, ROOT_A);
    await expect(registry.connect(w1).attest(100, ROOT_A))
      .to.be.revertedWithCustomError(registry, "AlreadyAttested");
  });

  it("defter küçültülemez (rollback reddedilir)", async function () {
    await registry.connect(w1).attest(100, ROOT_A);
    await registry.connect(w2).attest(100, ROOT_A);
    await expect(registry.connect(w1).attest(90, ROOT_B))
      .to.be.revertedWithCustomError(registry, "Rollback").withArgs(100, 90);
  });

  it("defter büyüdükçe yeni çapalar eklenir", async function () {
    for (const w of [w1, w2]) await registry.connect(w).attest(100, ROOT_A);
    for (const w of [w1, w3]) await registry.connect(w).attest(250, ROOT_B);
    expect(await registry.anchorCount()).to.equal(2);
    expect((await registry.latest()).size).to.equal(250);
  });

  it("aynı boyut için farklı kök: split-view kanıtı blokzincire yazılır", async function () {
    await registry.connect(w1).attest(100, ROOT_A);
    await expect(registry.connect(w3).attest(100, ROOT_C))
      .to.emit(registry, "ConflictDetected").withArgs(100, ROOT_A, ROOT_C, w3.address);
    // Sahte kök tek imzayla çapalanamaz; dürüst kök ikinci imzayla çapalanır
    await registry.connect(w2).attest(100, ROOT_A);
    expect((await registry.latest()).root).to.equal(ROOT_A);
    expect(await registry.anchorCount()).to.equal(1);
  });

  it("geç kalan üçüncü tanığın onayı ikinci bir çapa yaratmaz", async function () {
    for (const w of [w1, w2, w3]) await registry.connect(w).attest(100, ROOT_A);
    expect(await registry.anchorCount()).to.equal(1);
    expect(await registry.attestationCount(100, ROOT_A)).to.equal(3);
  });

  it("sözleşmeye Ether gönderilemez (para tutmaz)", async function () {
    await expect(owner.sendTransaction({ to: await registry.getAddress(), value: 1 }))
      .to.be.reverted;
  });

  it("gas maliyeti ölçülür", async function () {
    const r1 = await (await registry.connect(w1).attest(100, ROOT_A)).wait();
    const r2 = await (await registry.connect(w2).attest(100, ROOT_A)).wait();
    console.log(`        1. onay gas: ${r1.gasUsed}  |  çapalayan 2. onay gas: ${r2.gasUsed}`);
    expect(r2.gasUsed).to.be.greaterThan(r1.gasUsed);
  });
});
