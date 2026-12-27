// KimBaktı - Adım 6: tanıkların imzaladığı son kökü blokzincire yazar
//
// Her tanık sunucusundan (8101-8103) en son eş imzaladığı kontrol noktasını
// alır ve o tanığın Ethereum hesabıyla sözleşmeye `attest` gönderir.
// MetaMask'lı tanık paneli (web/witness.html) aynı işi elle, tarayıcıdan yapar.
//
// Çalıştırma:  npx hardhat run scripts/anchor.js --network localhost
//              npx hardhat run scripts/anchor.js --network sepolia
// (Önce python witness/round.py ile tanıklar imzalamış olmalı.)
const hre = require("hardhat");
const { ethers } = hre;
const deployment = require(`../deployments/${hre.network.name}.json`);

const WITNESS_URLS = {
  "tanik-1": "http://127.0.0.1:8101",
  "tanik-2": "http://127.0.0.1:8102",
  "tanik-3": "http://127.0.0.1:8103",
};

async function main() {
  const signers = await ethers.getSigners();
  const byAddress = Object.fromEntries(signers.map((s) => [s.address, s]));
  const registry = await ethers.getContractAt("CheckpointRegistry", deployment.address);

  for (const [name, url] of Object.entries(WITNESS_URLS)) {
    const res = await fetch(`${url}/latest`).catch(() => null);
    if (!res) {
      console.log(`  ${name}: tanık sunucusuna ulaşılamadı (${url}). python run_all.py açık mı?`);
      continue;
    }
    if (!res.ok) {
      console.log(`  ${name}: henüz eş imza yok. Önce: python witness/round.py`);
      continue;
    }
    const cp = await res.json();
    const signer = byAddress[deployment.witnesses[name]];
    try {
      const tx = await registry.connect(signer).attest(cp.size, "0x" + cp.root);
      const rc = await tx.wait();
      console.log(`  ${name}: boyut ${cp.size} onaylandı (gas: ${rc.gasUsed})`);
      if (deployment.explorer) console.log(`      ${deployment.explorer}/tx/${tx.hash}`);
    } catch (e) {
      console.log(`  ${name}: reddedildi -> ${e.shortMessage || e.message}`);
    }
  }

  const n = await registry.anchorCount();
  if (n > 0n) {
    const a = await registry.latest();
    console.log(`\nBlokzincirdeki son çapa: boyut ${a.size}, kök ${a.root.slice(0, 18)}... (toplam ${n} çapa)`);
  } else {
    console.log("\nHenüz çapa yok (yeterli tanık onayı toplanmadı).");
  }
}

main().catch((e) => { console.error(e); process.exitCode = 1; });
