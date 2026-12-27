// KimBaktı - tanik-1'deki test ETH'sini tanik-2 ve tanik-3'e paylaştırır
//
// Musluktan sadece tanik-1'e ETH almanız yeterli; bu betik diğer iki
// tanığa işlem ücretleri (gas) için yetecek kadar gönderir.
//
// Çalıştırma:  npx hardhat run scripts/fund.js --network sepolia
const { ethers } = require("hardhat");

const TARGET = ethers.parseEther("0.005");   // Her tanıkta en az bu kadar olsun

async function main() {
  const [t1, t2, t3] = await ethers.getSigners();
  const show = async (name, s) =>
    console.log(`  ${name} ${s.address}: ${ethers.formatEther(await ethers.provider.getBalance(s))} ETH`);

  console.log("Önce:");
  await show("tanik-1", t1); await show("tanik-2", t2); await show("tanik-3", t3);

  for (const [name, s] of [["tanik-2", t2], ["tanik-3", t3]]) {
    const bal = await ethers.provider.getBalance(s);
    if (bal >= TARGET) continue;
    const tx = await t1.sendTransaction({ to: s.address, value: TARGET - bal });
    console.log(`  tanik-1 -> ${name}: ${ethers.formatEther(TARGET - bal)} ETH gönderiliyor (${tx.hash})`);
    await tx.wait();
  }

  console.log("Sonra:");
  await show("tanik-1", t1); await show("tanik-2", t2); await show("tanik-3", t3);
}

main().catch((e) => { console.error(e.shortMessage || e.message); process.exitCode = 1; });
