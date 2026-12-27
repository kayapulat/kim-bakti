// KimBaktı - Sepolia için 3 tanık hesabı üretir (bir kez çalıştırılır)
//
// Çalıştırma (contracts klasöründe):  node scripts/new-keys.js
//
// Gizli anahtarlar contracts/secrets/sepolia-keys.json dosyasına yazılır.
// Bu dosya .gitignore'da: GitHub'a gitmez, kimseyle paylaşmayın.
// Hesaplar sadece TEST ağı için; içine asla gerçek ETH göndermeyin.
const fs = require("fs");
const path = require("path");
const { Wallet } = require("ethers");

const dir = path.join(__dirname, "..", "secrets");
const file = path.join(dir, "sepolia-keys.json");

if (fs.existsSync(file)) {
  console.log("Anahtarlar zaten var, üzerine yazılmadı:", file);
  const { witnesses } = JSON.parse(fs.readFileSync(file, "utf8"));
  witnesses.forEach((w) => console.log(`  ${w.name}: ${w.address}`));
  process.exit(0);
}

const witnesses = ["tanik-1", "tanik-2", "tanik-3"].map((name) => {
  const w = Wallet.createRandom();
  return { name, address: w.address, privateKey: w.privateKey };
});
fs.mkdirSync(dir, { recursive: true });
fs.writeFileSync(file, JSON.stringify({ witnesses }, null, 2));

console.log("3 tanık hesabı üretildi ve secrets/sepolia-keys.json dosyasına yazıldı:\n");
witnesses.forEach((w) => console.log(`  ${w.name}: ${w.address}`));
console.log("\n1) Musluktan (faucet) test ETH'sini şu adrese isteyin (tanik-1):");
console.log(`     ${witnesses[0].address}`);
console.log("2) MetaMask'a tanik-1'i eklemek için bu gizli anahtarı 'Import account' ile girin:");
console.log(`     ${witnesses[0].privateKey}`);
console.log("   (Sadece test ağında kullanın. Bu anahtarı kimseyle paylaşmayın.)");
