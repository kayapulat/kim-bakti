// KimBaktı - sözleşmeyi yükler
//
//   Yerel ağ:  npx hardhat run scripts/deploy.js --network localhost
//              Hesap #0 yükler; Hesap #1, #2, #3 tanik-1, tanik-2, tanik-3 olur.
//   Sepolia:   npx hardhat run scripts/deploy.js --network sepolia
//              secrets/sepolia-keys.json'daki üç tanık hesabı kullanılır;
//              sözleşmeyi tanik-1 yükler.
const fs = require("fs");
const path = require("path");
const hre = require("hardhat");
const { ethers } = hre;

const EXPLORERS = { sepolia: "https://sepolia.etherscan.io" };

async function main() {
  const net = hre.network.name;
  const signers = await ethers.getSigners();
  const [owner, t1, t2, t3] = net === "sepolia"
    ? [signers[0], signers[0], signers[1], signers[2]]
    : signers;
  if (!t3) throw new Error("Üç tanık hesabı bulunamadı. Sepolia için önce: node scripts/new-keys.js");

  const F = await ethers.getContractFactory("CheckpointRegistry", owner);
  const registry = await F.deploy([t1.address, t2.address, t3.address], 2);
  const receipt = await registry.deploymentTransaction().wait();
  const address = await registry.getAddress();

  const artifact = require("../artifacts/contracts/CheckpointRegistry.sol/CheckpointRegistry.json");
  const out = {
    network: net,
    address,
    chainId: Number((await ethers.provider.getNetwork()).chainId),
    deployBlock: receipt.blockNumber,
    explorer: EXPLORERS[net] || null,
    quorum: 2,
    witnesses: { "tanik-1": t1.address, "tanik-2": t2.address, "tanik-3": t3.address },
    abi: artifact.abi,
  };
  const dir = path.join(__dirname, "..", "deployments");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, `${net}.json`), JSON.stringify(out, null, 2));

  console.log(`CheckpointRegistry yüklendi (${net}): ${address}`);
  console.log(`Yükleme gas: ${receipt.gasUsed}`);
  if (out.explorer) console.log(`Etherscan: ${out.explorer}/address/${address}`);
  console.log("Tanık adresleri:", out.witnesses);
  console.log(`Bilgiler deployments/${net}.json dosyasına yazıldı.`);
}

main().catch((e) => { console.error(e.shortMessage || e.message); process.exitCode = 1; });
