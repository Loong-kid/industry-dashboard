"""Build a public address list and remaining original coinbases for the Patoshi hypothesis."""
import base64
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
import csv
import datetime as dt
from decimal import Decimal
import hashlib
import io
import re

import requests

from fetch_bitcoin_onchain import MEMPOOL, OUT, SATOSHIS, fetch
from fetch_cpu_companies import load, save

KEY_SOURCE = "https://github.com/bensig/patoshi-addresses"
KEY_COMMIT = "414637ce52aa4819926bf1934b2235ed182a0280"
KEY_CSV = f"https://raw.githubusercontent.com/bensig/patoshi-addresses/{KEY_COMMIT}/patoshi_pubkeys_COMPLETE.csv"
SPEND_SOURCE = "https://bitcoinyears.com/sleeping-giants/#patoshi"
SPEND_DATA = "https://bitcoinyears.com/data/patoshi.json"
DESTINATION = OUT / "patoshi_addresses.json"
GROUP_SIZE = 21_953
REWARD_SATS = 50 * SATOSHIS
# Transactions to verify independently while the rotating source catches up.
DIRECT_SPENDS = {
    30_150: "5dddee8cd4d1994baa42bd534c636a63128ca6825ad2e9f3dad39f18bfa9119d",
    30_178: "31fa458a6a5abf63a74c832ca904f2207a56cfa6fa1c8f73ff486e1f2dd93140",
}
BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
Coinbase = namedtuple("Coinbase", "height vout pubkey sats")


def address_for_key(key):
    """Mainnet P2PKH display form for an early P2PK public key."""
    key_hash = hashlib.new("ripemd160", hashlib.sha256(bytes.fromhex(key)).digest()).digest()
    payload = b"\0" + key_hash
    full = payload + hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    value = int.from_bytes(full, "big")
    digits = []
    while value:
        value, remainder = divmod(value, 58)
        digits.append(BASE58[remainder])
    return "1" * (len(full) - len(full.lstrip(b"\0"))) + "".join(reversed(digits))


def read_coinbases(text):
    coins = {}
    for row in csv.DictReader(io.StringIO(text)):
        height = int(row["Block Height"])
        vout = int(row["Output Index"])
        key = row["Address/Pubkey"]
        sats = Decimal(row["Amount (BTC)"]) * SATOSHIS
        if (height in coins or row["Script Type"] != "p2pk" or not re.fullmatch(r"04[0-9a-f]{128}", key)
                or vout < 0 or sats < REWARD_SATS or sats != sats.to_integral_value()):
            raise ValueError(f"Invalid Patoshi coinbase at block {height}")
        coins[height] = Coinbase(height, vout, key, int(sats))
    if len(coins) != GROUP_SIZE or 9 not in coins or len({coin.pubkey for coin in coins.values()}) != GROUP_SIZE:
        raise ValueError("Incomplete or duplicate Patoshi candidates")
    return coins


def spend_snapshot(payload):
    sample = payload["sample"]
    heights = base64.b64decode(payload["bits"], validate=True)
    if len(heights) * 8 < payload["max"]:
        raise ValueError("Truncated Patoshi block bitset")
    included = {height for height in range(payload["max"]) if heights[height // 8] & (1 << (height % 8))}
    spent = set(sample["moved"])
    oldest = dt.date.fromisoformat(sample["oldest_check"])
    latest = dt.date.fromisoformat(sample["newest_check"])
    checked = dt.datetime.fromisoformat(payload["updated"].replace("Z", "+00:00"))
    if (not sample["complete"] or len(included) != GROUP_SIZE or len(spent) != len(sample["moved"])
            or not spent <= included or sample["checked"] != GROUP_SIZE or 9 not in spent
            or sample["unspent"] != len(included - spent) or not oldest <= latest <= checked.date()):
        raise ValueError("Incomplete Patoshi spend snapshot")
    return included, spent, oldest.isoformat(), latest.isoformat(), checked.isoformat()


def esplora(path, *, prefer_blockstream=False):
    hosts = (MEMPOOL, "https://blockstream.info")
    for host in reversed(hosts) if prefer_blockstream else hosts:
        try:
            return fetch(f"{host}/api/{path}").json()
        except requests.RequestException as error:
            failure = error
    raise failure


def spend_record(tx):
    confirmed = tx["status"]
    return dict(height=confirmed["block_height"], txid=tx["txid"], block_time=confirmed["block_time"],
                date=dt.datetime.fromtimestamp(confirmed["block_time"], dt.timezone.utc).date().isoformat())


def verify_direct_spend(coin, script):
    txid = DIRECT_SPENDS[coin.height]
    spend = esplora(f"tx/{txid}", prefer_blockstream=True)
    if spend["txid"] == txid and spend["status"]["confirmed"]:
        for vin in spend["vin"]:
            prevout = vin.get("prevout")
            if vin.get("vout") != coin.vout or not prevout or prevout["scriptpubkey"] != script or prevout["value"] != coin.sats:
                continue
            original = esplora(f"tx/{vin['txid']}", prefer_blockstream=True)
            original_out = original["vout"][coin.vout]
            if (original["txid"] == vin["txid"] and original["status"]["confirmed"]
                    and original["status"]["block_height"] == coin.height and original["vin"][0]["is_coinbase"]
                    and original_out["scriptpubkey"] == script and original_out["value"] == coin.sats):
                return spend_record(spend)
    raise ValueError(f"Direct spend did not confirm the original coinbase for block {coin.height}")


def verify_coinbase(coin, expected_spent):
    """Check the actual P2PK script, which differs from the P2PKH display address."""
    script = f"41{coin.pubkey}ac"
    if expected_spent and coin.height in DIRECT_SPENDS:
        return verify_direct_spend(coin, script)
    script_hash = hashlib.sha256(bytes.fromhex(script)).hexdigest()
    transactions = [tx for tx in esplora(f"scripthash/{script_hash}/txs") if tx["status"]["confirmed"]]
    original = next(tx for tx in transactions if tx["status"]["block_height"] == coin.height and tx["vin"][0]["is_coinbase"])
    output = original["vout"][coin.vout]
    outpoint = (original["txid"], coin.vout)
    spent_tx = next((tx for tx in transactions if any(
        (vin.get("txid"), vin.get("vout")) == outpoint for vin in tx["vin"])), None)
    if output["scriptpubkey"] != script or output["value"] != coin.sats or (spent_tx is not None) != expected_spent:
        raise ValueError(f"Blockchain mismatch for Patoshi block {coin.height}")
    if not expected_spent:
        return None
    result = spend_record(spent_tx)
    if coin.height == 9:
        result["same_script_sats"] = sum(
            out["value"] for out in esplora(f"scripthash/{script_hash}/utxo") if out["status"]["confirmed"])
    return result


def assemble(coins, spent, verified, dates, supplemental):
    oldest, latest, checked = dates
    rows = [[coin.height, address_for_key(coin.pubkey), coin.sats, 0 if coin.height in spent else coin.sats]
            for coin in sorted(coins.values())]
    updated = max([latest, *(verified[height]["date"] for height in supplemental)])
    fetched = dt.datetime.now(dt.timezone.utc).date().isoformat() if supplemental else checked[:10]
    return dict(
        id="patoshi_addresses", name="사토시 추정 주소", updated=updated, fetched=fetched, stale_days=35,
        source="Bitcoin Years", source_url=SPEND_SOURCE, key_source_url=KEY_SOURCE,
        checked_from=oldest, checked_through=latest, source_updated=checked,
        highlighted_spends=sorted(DIRECT_SPENDS), supplemental_spends=sorted(supplemental), rows=rows,
        original_sats=sum(row[2] for row in rows), remaining_sats=sum(row[3] for row in rows),
        subsidy_remaining_sats=(len(rows) - len(spent)) * REWARD_SATS, spent_count=len(spent),
        spends={str(height): verified[height] for height in sorted(spent)},
    )


def collect():
    previous = load(DESTINATION, {})
    included, source_spent, oldest, latest, checked = spend_snapshot(fetch(SPEND_DATA).json())
    direct_heights = DIRECT_SPENDS.keys()
    if not direct_heights <= included:
        raise ValueError("Direct spend is outside the Patoshi candidate list")
    spent = source_spent | direct_heights
    previous_snapshot = previous.get("source_updated", "")
    previous_spends = previous.get("spends", {})
    previous_by_height = {int(height): spend for height, spend in previous_spends.items()}
    same_snapshot = checked == previous_snapshot
    if checked < previous_snapshot:
        print("Patoshi spend snapshot unchanged:", checked, flush=True)
        return
    if not previous_by_height.keys() <= spent:
        raise ValueError("Previously confirmed spends missing from snapshot")
    # A supplemental spend can arrive before the next full upstream snapshot.
    # Reuse the already verified transactions when that snapshot is unchanged.
    verified = {
        height: spend for height, spend in previous_by_height.items()
        if same_snapshot and spend.get("date") and (height not in direct_heights or spend.get("block_time"))
    }
    if same_snapshot and verified.keys() == spent:
        print("Patoshi spend snapshot unchanged:", checked, flush=True)
        return
    coins = read_coinbases(fetch(KEY_CSV).text)
    if set(coins) != included:
        raise ValueError("Candidate list and spend snapshot refer to different block sets")
    checks = spent - verified.keys()
    if not same_snapshot:
        # Check each reported spend, every reward with fees, and a sample at each end.
        heights = sorted(coins)
        checks |= {h for h, coin in coins.items() if coin.sats != REWARD_SATS} | set(heights[:3] + heights[-3:])
    with ThreadPoolExecutor(max_workers=4) as pool:
        for height, result in zip(sorted(checks), pool.map(lambda h: verify_coinbase(coins[h], h in spent), sorted(checks))):
            if result is not None:
                verified[height] = result
    doc = assemble(coins, spent, verified, (oldest, latest, checked), direct_heights - source_spent)
    save(DESTINATION, doc)
    print(doc["id"], doc["updated"], len(doc["rows"]), doc["spent_count"], "spent;",
          doc["remaining_sats"] / SATOSHIS, "BTC unspent", flush=True)


if __name__ == "__main__":
    collect()
