// KimBaktı - Adım 9, Deney 4: Blokzincir maliyeti (gerçek işlemlerden)
//
// Sözleşmenin yüklendiği bloktan bugüne kadar blokzincirdeki bütün onay
// (attest) işlemlerini bulur, makbuzlarından GERÇEKTE harcanan gas'ı okur.
//
// Çalıştırma:  npx hardhat run scripts/gas-report.js --network sepolia
//   İsteğe bağlı dolar karşılığı (PowerShell):  $env:ETH_USD="3000"; npx hardhat run ...
const fs = require("fs");
const path = require("path");
const hre = require("hardhat");
const { ethers } = hre;

const CHUNK = 9000;   // Herkese açık RPC'lerin olay sorgusu sınırı

async function main() {
  const dep = require(`../deployments/${hre.network.name}.json`);
  const provider = ethers.provider;
  const c = await ethers.getContractAt("CheckpointRegistry", dep.address);
  const last = await provider.getBlockNumber();
  const from = dep.deployBlock || 0;

  let events = [];
  for (let b = from; b <= last; b += CHUNK)
    events = events.concat(await c.queryFilter("*", b, Math.min(b + CHUNK - 1, last)));
  const attestTxs = [...new Set(events.filter((e) => e.fragment.name === "Attested").map((e) => e.transactionHash))];
  const anchoredTxs = new Set(events.filter((e) => e.fragment.name === "Anchored").map((e) => e.transactionHash));

  const rows = [];
  for (const h of attestTxs) {
    const r = await provider.getTransactionReceipt(h);
    rows.push({ hash: h, gas: Number(r.gasUsed), price: Number(r.gasPrice), anchoring: anchoredTxs.has(h) });
  }

  // Yükleme işlemi (deploy): yükleme bloğundaki işlemler arasında aranır
  let deployGas = null;
  const block = await provider.getBlock(from, true);
  for (const tx of block ? block.prefetchedTransactions : []) {
    const r = await provider.getTransactionReceipt(tx.hash);
    if (r && r.contractAddress && r.contractAddress.toLowerCase() === dep.address.toLowerCase())
      deployGas = Number(r.gasUsed);
  }

  const avg = (xs) => (xs.length ? Math.round(xs.reduce((a, b) => a + b, 0) / xs.length) : 0);
  const plain = rows.filter((r) => !r.anchoring);
  const anch = rows.filter((r) => r.anchoring);
  const plainGas = avg(plain.map((r) => r.gas));
  const anchorGas = avg(anch.map((r) => r.gas));
  const priceGwei = rows.length ? rows.reduce((a, r) => a + r.price, 0) / rows.length / 1e9 : 0;
  // Bir çapa = çapalamayan 2 onay (ilk tanık ve üçüncü tanık) + çapalayan 1 onay
  const perAnchor = 2 * plainGas + anchorGas;
  const ethUsd = Number(process.env.ETH_USD || 0);

  const cost = (gas, gwei) => (gas * gwei) / 1e9;   // ETH
  const fmt = (eth) => `${eth.toFixed(6)} ETH` + (ethUsd ? ` (~$${(eth * ethUsd).toFixed(4)})` : "");

  console.log(`Ağ: ${hre.network.name}, sözleşme ${dep.address}`);
  console.log(`İncelenen onay işlemi: ${rows.length} (çapalayan: ${anch.length}), çapa sayısı: ${anchoredTxs.size}\n`);
  console.log(`  Sözleşme yükleme (bir kez):  ${deployGas ?? "?"} gas`);
  console.log(`  Onay (çapalamayan):          ${plainGas} gas (ortalama, ${plain.length} işlem)`);
  console.log(`  Onay (çapalayan):            ${anchorGas} gas (ortalama, ${anch.length} işlem)`);
  console.log(`  Bir çapa, 3 tanık:           ${perAnchor} gas`);
  console.log(`  Ölçülen ortalama gas fiyatı: ${priceGwei.toFixed(3)} gwei (${hre.network.name})\n`);

  console.log("Senaryo: her saat bir çapa (günde 24), ayda ~9.300 erişim yapan bir hastane");
  const perDay = 24 * perAnchor;
  const accessesPerDay = 9339 / 30;
  for (const gwei of [priceGwei, 1, 10]) {
    console.log(`  ${gwei.toFixed(2).padStart(6)} gwei: çapa başına ${fmt(cost(perAnchor, gwei))}, ` +
                `günde ${fmt(cost(perDay, gwei))}, erişim başına ${fmt(cost(perDay / accessesPerDay, gwei))}`);
  }
  console.log(`  Günde 1 çapa yapılırsa maliyet 24 kat düşer: ${priceGwei.toFixed(2)} gwei ile günde ${fmt(cost(perAnchor, priceGwei))}`);
  if (!ethUsd) console.log("  (Dolar karşılığı için ETH_USD ortam değişkenini verin.)");
  console.log("\nNot: Maliyet erişim sayısından BAĞIMSIZDIR; bir çapa ister 10 ister 1 milyon kaydı mühürler.");

  const out = { network: hre.network.name, address: dep.address, attest_txs: rows.length, anchors: anchoredTxs.size,
                deploy_gas: deployGas, attest_plain_gas: plainGas, attest_anchoring_gas: anchorGas,
                per_anchor_gas: perAnchor, measured_gas_price_gwei: priceGwei, eth_usd: ethUsd || null };
  const dir = path.join(__dirname, "..", "..", "experiments", "results");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, `gas_${hre.network.name}.json`), JSON.stringify(out, null, 2));
  console.log(`\nSonuç: experiments/results/gas_${hre.network.name}.json`);
}

main().catch((e) => { console.error(e.shortMessage || e.message); process.exitCode = 1; });
