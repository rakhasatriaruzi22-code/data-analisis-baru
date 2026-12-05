"""Weighted FP-Growth implementation for Ranara Analytics.

Each daily row is treated as one observation/transaction. Items are products
with quantity > 0. Weighted Support is calculated using the supplied
transaction weights; it does not turn daily aggregates into receipt-level data.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from time import perf_counter
from typing import Iterable

import pandas as pd

BIASA = "FP-Growth Biasa"
TOTAL_UNIT = "Weighted Support (Total Unit)"
BOBOT_ITEM = "Weighted Support (Bobot Produk)"
METODE = [BIASA, TOTAL_UNIT, BOBOT_ITEM]


@dataclass
class FPNode:
    item: str | None
    weight: float = 0.0
    parent: "FPNode | None" = None
    children: dict[str, "FPNode"] = field(default_factory=dict)
    next: "FPNode | None" = None


class FPTree:
    def __init__(self, transactions: list[tuple[list[str], float]], total_weight: float, min_support: float):
        self.root = FPNode(None)
        self.total_weight = float(total_weight)
        self.min_support = float(min_support)
        self.header: dict[str, dict[str, object]] = {}

        frequencies: dict[str, float] = {}
        for items, weight in transactions:
            for item in set(items):
                frequencies[item] = frequencies.get(item, 0.0) + float(weight)

        cutoff = self.min_support * self.total_weight
        frequent = {item: value for item, value in frequencies.items() if value + 1e-12 >= cutoff}
        self.header = {
            item: {"weight": value, "head": None, "tail": None}
            for item, value in frequent.items()
        }
        self.order = {item: idx for idx, item in enumerate(
            sorted(frequent, key=lambda x: (-frequent[x], x))
        )}

        for items, weight in transactions:
            filtered = [x for x in set(items) if x in frequent]
            filtered.sort(key=lambda x: self.order[x])
            self._insert(filtered, float(weight))

    def _insert(self, items: list[str], weight: float) -> None:
        node = self.root
        for item in items:
            child = node.children.get(item)
            if child is None:
                child = FPNode(item, 0.0, node)
                node.children[item] = child
                entry = self.header[item]
                if entry["head"] is None:
                    entry["head"] = child
                else:
                    entry["tail"].next = child
                entry["tail"] = child
            child.weight += weight
            node = child

    def conditional_base(self, item: str) -> list[tuple[list[str], float]]:
        base: list[tuple[list[str], float]] = []
        node = self.header[item]["head"]
        while node is not None:
            prefix: list[str] = []
            parent = node.parent
            while parent is not None and parent.item is not None:
                prefix.append(parent.item)
                parent = parent.parent
            if prefix:
                base.append((list(reversed(prefix)), node.weight))
            node = node.next
        return base

    def node_rows(self) -> list[dict]:
        rows = []
        stack = [(self.root, 0, "ROOT")]
        while stack:
            node, depth, parent = stack.pop()
            for item, child in sorted(node.children.items()):
                rows.append({
                    "Level": depth + 1,
                    "Produk": item,
                    "Bobot node": child.weight,
                    "Parent": parent,
                })
                stack.append((child, depth + 1, item))
        return rows


def _mine(tree: FPTree, prefix: tuple[str, ...], output: dict[frozenset[str], float], max_len: int) -> None:
    # Low-frequency-first traversal is the standard FP-Growth mining order.
    items = sorted(tree.header, key=lambda x: (float(tree.header[x]["weight"]), x))
    for item in items:
        pattern = prefix + (item,)
        if len(pattern) > max_len:
            continue
        key = frozenset(pattern)
        output[key] = float(tree.header[item]["weight"])
        if len(pattern) < max_len:
            base = tree.conditional_base(item)
            if base:
                conditional = FPTree(base, tree.total_weight, tree.min_support)
                if conditional.header:
                    _mine(conditional, pattern, output, max_len)


def bobot_transaksi(data: pd.DataFrame, metode: str) -> pd.Series:
    if metode == BIASA:
        return pd.Series(1.0, index=data.index)
    if metode == TOTAL_UNIT:
        return data.sum(axis=1).astype(float)
    if metode == BOBOT_ITEM:
        totals = data.sum(axis=0).astype(float)
        max_total = float(totals.max()) if len(totals) else 0.0
        item_weights = totals / max_total if max_total > 0 else totals * 0.0
        active = data.gt(0)
        counts = active.sum(axis=1).replace(0, 1)
        return active.mul(item_weights, axis=1).sum(axis=1).div(counts).astype(float)
    raise ValueError(f"Metode tidak dikenal: {metode}")


def transaksi_dari_data(data: pd.DataFrame, weights: pd.Series) -> list[tuple[list[str], float]]:
    txs = []
    for idx, row in data.iterrows():
        items = [str(col) for col, value in row.items() if float(value) > 0]
        weight = float(weights.loc[idx])
        if items and weight > 0:
            txs.append((items, weight))
    return txs


def support_biasa(data: pd.DataFrame, itemset: frozenset[str]) -> float:
    if data.empty:
        return 0.0
    mask = data[list(itemset)].gt(0).all(axis=1)
    return float(mask.mean())


def buat_itemset_df(data: pd.DataFrame, weighted_counts: dict[frozenset[str], float], total_weight: float) -> pd.DataFrame:
    rows = []
    for itemset, count in weighted_counts.items():
        if not itemset:
            continue
        biasa = support_biasa(data, itemset)
        ws = float(count / total_weight) if total_weight > 0 else 0.0
        rows.append({
            "Itemset": ", ".join(sorted(itemset)),
            "Jumlah produk": len(itemset),
            "Support biasa": biasa,
            "Weighted support": ws,
            "Selisih": ws - biasa,
            "Jumlah hari": int((data[list(itemset)].gt(0).all(axis=1)).sum()),
            "_set": itemset,
        })
    if not rows:
        return pd.DataFrame(columns=["Itemset", "Jumlah produk", "Support biasa", "Weighted support", "Selisih", "Jumlah hari"])
    result = pd.DataFrame(rows).sort_values(
        ["Jumlah produk", "Weighted support", "Support biasa"],
        ascending=[True, False, False],
    ).reset_index(drop=True)
    return result


def buat_aturan(data: pd.DataFrame, itemsets: dict[frozenset[str], float], total_weight: float, min_conf: float) -> pd.DataFrame:
    rows = []
    ws_lookup = {k: (v / total_weight if total_weight else 0.0) for k, v in itemsets.items()}
    all_items = sorted(data.columns.astype(str).tolist())
    for full, weighted_count in itemsets.items():
        if len(full) < 2:
            continue
        ws_full = ws_lookup[full]
        sup_full = support_biasa(data, full)
        ordered = sorted(full)
        for size in range(1, len(ordered)):
            for left_tuple in combinations(ordered, size):
                left = frozenset(left_tuple)
                right = full - left
                ws_left = ws_lookup.get(left)
                if ws_left is None:
                    continue
                ws_right = ws_lookup.get(right)
                if ws_right is None:
                    # Subsets of a frequent itemset should be frequent; this is
                    # a defensive fallback for floating-point boundary cases.
                    continue
                wconf = ws_full / ws_left if ws_left > 0 else 0.0
                if wconf + 1e-12 < min_conf:
                    continue
                sup_left = support_biasa(data, left)
                sup_right = support_biasa(data, right)
                conf = sup_full / sup_left if sup_left > 0 else 0.0
                lift = conf / sup_right if sup_right > 0 else 0.0
                wlift = wconf / ws_right if ws_right > 0 else 0.0
                kiri, kanan = ", ".join(sorted(left)), ", ".join(sorted(right))
                rows.append({
                    "Aturan": f"{kiri} → {kanan}",
                    "Jika terjual": kiri,
                    "Maka terjual": kanan,
                    "Support biasa": sup_full,
                    "Weighted support": ws_full,
                    "Confidence biasa": conf,
                    "Weighted confidence": wconf,
                    "Lift biasa": lift,
                    "Weighted lift": wlift,
                })
    cols = ["Aturan", "Jika terjual", "Maka terjual", "Support biasa", "Weighted support", "Confidence biasa", "Weighted confidence", "Lift biasa", "Weighted lift"]
    if not rows:
        return pd.DataFrame(columns=cols)
    return pd.DataFrame(rows, columns=cols).sort_values(
        ["Weighted lift", "Weighted confidence", "Weighted support"],
        ascending=False,
    ).reset_index(drop=True)


def analisis_metode(data: pd.DataFrame, metode: str, min_sup: float, min_conf: float, max_len: int = 5) -> dict:
    started = perf_counter()
    weights = bobot_transaksi(data, metode)
    txs = transaksi_dari_data(data, weights)
    total_weight = float(weights.sum())
    tree = FPTree(txs, total_weight, min_sup)
    counts: dict[frozenset[str], float] = {}
    if tree.header:
        _mine(tree, tuple(), counts, max_len)
    itemset_df = buat_itemset_df(data, counts, total_weight)
    rules_df = buat_aturan(data, counts, total_weight, min_conf)
    elapsed = (perf_counter() - started) * 1000
    return {
        "metode": metode,
        "bobot": weights,
        "transaksi": txs,
        "total_bobot": total_weight,
        "frequent": counts,
        "itemset": itemset_df,
        "aturan": rules_df,
        "tree": tree,
        "waktu_ms": elapsed,
        "jumlah_itemset": len(itemset_df),
        "jumlah_itemset_multi": int((itemset_df["Jumlah produk"] >= 2).sum()) if not itemset_df.empty else 0,
        "jumlah_aturan": len(rules_df),
    }


def bandingkan_tiga_metode(data: pd.DataFrame, min_sup: float, min_conf: float, max_len: int = 5) -> dict:
    hasil = {
        metode: analisis_metode(data, metode, min_sup, min_conf, max_len)
        for metode in METODE
    }
    ringkasan = []
    biasa_itemsets = hasil[BIASA]["frequent"]
    biasa_rules = set(hasil[BIASA]["aturan"]["Aturan"].tolist())
    vs_biasa = {}
    for metode, res in hasil.items():
        itemset_keys = set(res["frequent"])
        rule_keys = set(res["aturan"]["Aturan"].tolist())
        ringkasan.append({
            "Metode": metode,
            "Frequent itemset": res["jumlah_itemset"],
            "Kombinasi (>=2 produk)": res["jumlah_itemset_multi"],
            "Aturan asosiasi": res["jumlah_aturan"],
            "Rata-rata WS/Support": float(res["itemset"]["Weighted support"].mean()) if not res["itemset"].empty else 0.0,
            "Rata-rata WConf/Conf": float(res["aturan"]["Weighted confidence"].mean()) if not res["aturan"].empty else 0.0,
            "Rata-rata WLift/Lift": float(res["aturan"]["Weighted lift"].mean()) if not res["aturan"].empty else 0.0,
            "Waktu komputasi (ms)": res["waktu_ms"],
        })
        if metode != BIASA:
            vs_biasa[metode] = {
                "hanya_ws_itemset": [", ".join(sorted(x)) for x in sorted(itemset_keys - set(biasa_itemsets), key=lambda s: (len(s), sorted(s)))],
                "hanya_biasa_itemset": [", ".join(sorted(x)) for x in sorted(set(biasa_itemsets) - itemset_keys, key=lambda s: (len(s), sorted(s)))],
                "hanya_ws_aturan": sorted(rule_keys - biasa_rules),
                "hanya_biasa_aturan": sorted(biasa_rules - rule_keys),
            }
    return {"hasil": hasil, "ringkasan": pd.DataFrame(ringkasan), "vs_biasa": vs_biasa}


def rekomendasi_bundling(hasil: dict) -> pd.DataFrame:
    rules = hasil["aturan"]
    itemsets = hasil["itemset"]
    if itemsets.empty:
        return pd.DataFrame()
    multi = itemsets[itemsets["Jumlah produk"] >= 2].copy()
    if multi.empty:
        return pd.DataFrame()
    lift_map: dict[str, float] = {}
    conf_map: dict[str, float] = {}
    rule_map: dict[str, str] = {}
    if not rules.empty:
        for _, row in rules.iterrows():
            key = row["Jika terjual"] + ", " + row["Maka terjual"]
            lift_map[key] = max(lift_map.get(key, 0.0), float(row["Weighted lift"]))
            conf_map[key] = max(conf_map.get(key, 0.0), float(row["Weighted confidence"]))
            rule_map[key] = row["Aturan"]
    rows = []
    for _, row in multi.iterrows():
        products = [p.strip() for p in row["Itemset"].split(",")]
        related = [k for k in lift_map if all(p in k for p in products)]
        lift = max((lift_map[k] for k in related), default=0.0)
        conf = max((conf_map[k] for k in related), default=0.0)
        rule = rule_map[related[0]] if related else "Belum ada aturan asosiasi yang lolos confidence"
        if lift > 1.05:
            status = "Prioritas tinggi"
        elif lift > 1.0:
            status = "Kandidat positif"
        else:
            status = "Perlu evaluasi"
        rows.append({
            "Paket Bundling": row["Itemset"],
            "Tipe paket": "Duo" if len(products) == 2 else "Combo",
            "Jumlah produk": len(products),
            "Weighted support": row["Weighted support"],
            "Support biasa": row["Support biasa"],
            "Jumlah hari": row["Jumlah hari"],
            "Weighted confidence": conf,
            "Weighted lift": lift,
            "Aturan terkuat": rule,
            "Status rekomendasi": status,
            "Alasan bundling": "Produk muncul bersama pada sejumlah hari pengamatan; validasi dengan data struk diperlukan sebelum menyimpulkan pembelian bersamaan.",
        })
    return pd.DataFrame(rows).sort_values(
        ["Weighted lift", "Weighted support"], ascending=False
    ).reset_index(drop=True)
