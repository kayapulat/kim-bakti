require("@nomicfoundation/hardhat-toolbox");
const fs = require("fs");
const path = require("path");

// Sepolia tanık anahtarları: `node scripts/new-keys.js` ile üretilir ve
// contracts/secrets/ klasöründe durur. Bu klasör GitHub'a GÖNDERİLMEZ.
const KEYS_FILE = path.join(__dirname, "secrets", "sepolia-keys.json");
const sepoliaAccounts = fs.existsSync(KEYS_FILE)
  ? JSON.parse(fs.readFileSync(KEYS_FILE, "utf8")).witnesses.map((w) => w.privateKey)
  : [];

/** Hardhat ayarları: Solidity derleyici sürümü ve ağlar. */
module.exports = {
  solidity: {
    version: "0.8.28",
    settings: { optimizer: { enabled: true, runs: 200 } },
  },
  networks: {
    // Yerel ağ (`npx hardhat node`), zincir kimliği 1337
    hardhat: { chainId: 1337 },
    localhost: { url: "http://127.0.0.1:8545", chainId: 1337 },
    // Ethereum'un herkese açık test ağı. Ücretsiz, herkese açık bir RPC kullanır;
    // isterseniz SEPOLIA_RPC_URL ortam değişkeniyle başka bir RPC verebilirsiniz.
    sepolia: {
      url: process.env.SEPOLIA_RPC_URL || "https://ethereum-sepolia-rpc.publicnode.com",
      chainId: 11155111,
      accounts: sepoliaAccounts,
    },
  },
  gasReporter: {
    enabled: process.env.REPORT_GAS === "1",
  },
};
