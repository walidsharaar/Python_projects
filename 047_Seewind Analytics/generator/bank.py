"""Source 3: house bank, delivered as monthly ISO 20022 camt.053 account statements (XML).

Contains SEPA direct debit collections for the CRM mandates, returned debits
(Rücklastschriften) with reason codes, incoming bank transfers and account fees.
"""

from __future__ import annotations

import random
import shutil
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from .common import (
    DefectLog,
    Settings,
    add_business_days,
    collection_day,
    german_iban,
    money,
    month_end,
    month_starts,
    random_datetime,
)
from .crm import Crm

NS = "urn:iso:std:iso:20022:tech:xsd:camt.053.001.08"
OWN_IBAN = "DE89200400000123456789"
OWN_BIC = "COBADEFFXXX"
RETURN_REASONS = {"AM04": 45, "MD06": 25, "AC04": 15, "MS02": 10, "AC06": 5}
RETURN_TEXT = {
    "AM04": "Deckung unzureichend",
    "MD06": "Rückgabe auf Verlangen des Zahlers",
    "AC04": "Konto erloschen",
    "MS02": "Widerspruch durch Zahler",
    "AC06": "Konto gesperrt",
}
REMITTANCE = [
    "Spende",
    "Spende Seewind",
    "SPENDE",
    "Spende {sid}",
    "Spendennr. {sid}",
    "Für eure Arbeit, danke!",
    "Spende Meeresschutz",
    "{sid} Spende Weihnachten",
    "Zuwendung",
    "Spende - bitte keine Quittung",
]


@dataclass
class Entry:
    booking_date: date
    amount: Decimal
    credit: bool  # CRDT (money in) or DBIT (money out)
    kind: str  # dd, dd_return, transfer, fee
    end_to_end_id: str | None = None
    mandate_id: str | None = None
    party_name: str | None = None
    party_iban: str | None = None
    remittance: str | None = None
    return_reason: str | None = None


def _collects(mandate: dict, month: date) -> bool:
    signed = mandate["signed_date"]
    first = date(signed.year + signed.month // 12, signed.month % 12 + 1, 1)
    if month < first:
        return False
    diff = (month.year - signed.year) * 12 + month.month - signed.month
    freq = mandate["frequency"]
    return freq == "M" or (freq == "Q" and diff % 3 == 0) or (freq == "Y" and diff % 12 == 0)


def build(cfg: Settings, rng: random.Random, crm: Crm, defects: DefectLog) -> list[Entry]:
    entries: list[Entry] = []
    returns = 0
    for month in month_starts(cfg.start, cfg.end):
        due = collection_day(month.year, month.month)
        if due > cfg.end:
            continue
        for m in crm.mandates:
            if not _collects(m, month):
                continue
            if m["cancelled_date"] and m["signed_date"] <= m["cancelled_date"] <= due:
                continue
            e2e = f"{m['mandate_id']}-{month:%Y%m}"
            amount = money(m["amount"])
            entries.append(
                Entry(
                    due,
                    amount,
                    True,
                    "dd",
                    e2e,
                    m["mandate_id"],
                    m["account_holder"],
                    m["iban"],
                    f"Spende {month:%m/%Y}",
                )
            )
            if rng.random() < 0.025:
                reason = _pick(rng, RETURN_REASONS)
                lag = rng.randint(25, 40) if reason == "MD06" else rng.randint(2, 6)
                booked = add_business_days(due, lag)
                if booked <= cfg.end:
                    returns += 1
                    entries.append(
                        Entry(
                            booked,
                            amount,
                            False,
                            "dd_return",
                            e2e,
                            m["mandate_id"],
                            m["account_holder"],
                            m["iban"],
                            f"RUECKLASTSCHRIFT {RETURN_TEXT[reason]}",
                            reason,
                        )
                    )

    # Bank transfers from supporters without a mandate, plus anonymous donors
    with_mandate = {m["supporter_id"] for m in crm.mandates}
    transfer_donors = [
        s
        for s in crm.supporters
        if s["supporter_id"] not in with_mandate and s["status"] == "active" and rng.random() < 0.12
    ]
    for s in transfer_donors:
        for _ in range(rng.randint(1, 4)):
            booked = random_datetime(rng, max(cfg.start, s["created_at"].date()), cfg.end).date()
            if rng.random() < 0.3:  # Christmas peak
                booked = date(booked.year, 12, rng.randint(1, 30))
                if booked > cfg.end or booked < cfg.start:
                    continue
            booked = _next_business_day(booked)
            text = rng.choice(REMITTANCE).format(sid=s["supporter_id"])
            entries.append(
                Entry(
                    booked,
                    money(rng.choice([20, 25, 30, 50, 50, 100, 100, 150, 200, 250, 500])),
                    True,
                    "transfer",
                    "NOTPROVIDED",
                    None,
                    f"{s['first_name']} {s['last_name']}",
                    german_iban(rng),
                    text,
                )
            )
    for _ in range(cfg.n(700)):
        booked = _next_business_day(random_datetime(rng, cfg.start, cfg.end).date())
        if booked > cfg.end:
            continue
        entries.append(
            Entry(
                booked,
                money(rng.choice([10, 20, 50, 100, 30, 15])),
                True,
                "transfer",
                "NOTPROVIDED",
                None,
                rng.choice(
                    [
                        "UNBEKANNT",
                        "Anonym",
                        "Fam. Petersen",
                        "Kirchengemeinde St. Jakobi",
                        "Grundschule am Park",
                        "Laufgruppe Alster",
                    ]
                ),
                german_iban(rng),
                rng.choice(REMITTANCE).format(sid="").strip(),
            )
        )

    # Monthly account fees
    for month in month_starts(cfg.start, cfg.end):
        n_dd = sum(
            1
            for e in entries
            if e.kind == "dd"
            and e.booking_date.year == month.year
            and e.booking_date.month == month.month
        )
        fee_day = month_end(month)
        while fee_day.weekday() >= 5:
            fee_day -= timedelta(days=1)
        if fee_day <= cfg.end:
            entries.append(
                Entry(
                    fee_day,
                    money(12.90 + n_dd * 0.04),
                    False,
                    "fee",
                    remittance=f"Entgelte {month:%m/%Y}: Kontoführung, {n_dd} Lastschrifteinzüge",
                )
            )

    defects.add(
        "bank",
        f"{returns} returned direct debits (Rücklastschriften): CdtDbtInd DBIT, "
        "same EndToEndId as the original collection, reason code in RtrInf. "
        "MD06 returns arrive 5–8 weeks later, sometimes in a later statement.",
    )
    defects.add(
        "bank",
        "Transfers have EndToEndId NOTPROVIDED; the supporter id only appears in "
        "free-text remittance info (Ustrd), and only sometimes.",
    )
    return entries


def _pick(rng: random.Random, options: dict) -> str:
    keys = list(options)
    return rng.choices(keys, weights=list(options.values()))[0]


def _next_business_day(d: date) -> date:
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def _sub(parent: ET.Element, tag: str, text: str | None = None, **attrib: str) -> ET.Element:
    el = ET.SubElement(parent, tag, attrib)
    if text is not None:
        el.text = text
    return el


def _statement(month: date, seq: int, entries: list[Entry], opening: Decimal) -> ET.ElementTree:
    credit = sum((e.amount for e in entries if e.credit), Decimal(0))
    debit = sum((e.amount for e in entries if not e.credit), Decimal(0))
    closing = opening + credit - debit
    created = f"{month_end(month) + timedelta(days=1):%Y-%m-%d}T06:00:00+01:00"

    root = ET.Element("Document", xmlns=NS)
    stmt_root = _sub(root, "BkToCstmrStmt")
    hdr = _sub(stmt_root, "GrpHdr")
    _sub(hdr, "MsgId", f"SWB-CAMT053-{month:%Y%m}")
    _sub(hdr, "CreDtTm", created)
    stmt = _sub(stmt_root, "Stmt")
    _sub(stmt, "Id", f"{OWN_IBAN}-{month:%Y%m}")
    _sub(stmt, "ElctrncSeqNb", str(seq))
    _sub(stmt, "CreDtTm", created)
    period = _sub(stmt, "FrToDt")
    _sub(period, "FrDtTm", f"{month:%Y-%m-%d}T00:00:00+01:00")
    _sub(period, "ToDtTm", f"{month_end(month):%Y-%m-%d}T23:59:59+01:00")
    acct = _sub(stmt, "Acct")
    _sub(_sub(acct, "Id"), "IBAN", OWN_IBAN)
    _sub(acct, "Ccy", "EUR")
    _sub(_sub(acct, "Ownr"), "Nm", "Seewind e.V.")
    _sub(_sub(_sub(acct, "Svcr"), "FinInstnId"), "BICFI", OWN_BIC)
    for code, amount, day in (("OPBD", opening, month), ("CLBD", closing, month_end(month))):
        bal = _sub(stmt, "Bal")
        _sub(_sub(_sub(bal, "Tp"), "CdOrPrtry"), "Cd", code)
        _sub(bal, "Amt", f"{abs(amount):.2f}", Ccy="EUR")
        _sub(bal, "CdtDbtInd", "CRDT" if amount >= 0 else "DBIT")
        _sub(_sub(bal, "Dt"), "Dt", f"{day:%Y-%m-%d}")
    summary = _sub(_sub(stmt, "TxsSummry"), "TtlNtries")
    _sub(summary, "NbOfNtries", str(len(entries)))
    net = _sub(summary, "TtlNetNtry")
    _sub(net, "Amt", f"{abs(credit - debit):.2f}")
    _sub(net, "CdtDbtInd", "CRDT" if credit >= debit else "DBIT")

    families = {
        "dd": ("PMNT", "RDDT", "ESDD"),
        "dd_return": ("PMNT", "RDDT", "UPDD"),
        "transfer": ("PMNT", "RCDT", "ESCT"),
        "fee": ("ACMT", "MDOP", "CHRG"),
    }
    for i, e in enumerate(entries, start=1):
        ntry = _sub(stmt, "Ntry")
        _sub(ntry, "NtryRef", f"{month:%Y%m}{i:06d}")
        _sub(ntry, "Amt", f"{e.amount:.2f}", Ccy="EUR")
        _sub(ntry, "CdtDbtInd", "CRDT" if e.credit else "DBIT")
        if e.kind == "dd_return":
            _sub(ntry, "RvslInd", "true")
        _sub(_sub(ntry, "Sts"), "Cd", "BOOK")
        _sub(_sub(ntry, "BookgDt"), "Dt", f"{e.booking_date:%Y-%m-%d}")
        _sub(_sub(ntry, "ValDt"), "Dt", f"{e.booking_date:%Y-%m-%d}")
        _sub(ntry, "AcctSvcrRef", f"CBK{e.booking_date:%Y%m%d}{i:07d}")
        domain, family, sub_family = families[e.kind]
        dom = _sub(_sub(ntry, "BkTxCd"), "Domn")
        _sub(dom, "Cd", domain)
        fmly = _sub(dom, "Fmly")
        _sub(fmly, "Cd", family)
        _sub(fmly, "SubFmlyCd", sub_family)
        tx = _sub(_sub(ntry, "NtryDtls"), "TxDtls")
        if e.end_to_end_id or e.mandate_id:
            refs = _sub(tx, "Refs")
            _sub(refs, "EndToEndId", e.end_to_end_id or "NOTPROVIDED")
            if e.mandate_id:
                _sub(refs, "MndtId", e.mandate_id)
        if e.party_name:
            parties = _sub(tx, "RltdPties")
            _sub(_sub(_sub(parties, "Dbtr"), "Pty"), "Nm", e.party_name)
            _sub(_sub(_sub(parties, "DbtrAcct"), "Id"), "IBAN", e.party_iban)
        if e.remittance:
            _sub(_sub(tx, "RmtInf"), "Ustrd", e.remittance)
        if e.return_reason:
            rtr = _sub(tx, "RtrInf")
            _sub(_sub(rtr, "Rsn"), "Cd", e.return_reason)
            _sub(rtr, "AddtlInf", RETURN_TEXT[e.return_reason])
    ET.indent(root, space="")
    return ET.ElementTree(root)


def write(cfg: Settings, entries: list[Entry], defects: DefectLog) -> list[Path]:
    out = cfg.out_dir / "bank"
    out.mkdir(parents=True, exist_ok=True)
    by_month: dict[date, list[Entry]] = defaultdict(list)
    for e in entries:
        by_month[date(e.booking_date.year, e.booking_date.month, 1)].append(e)

    paths = []
    balance = Decimal("184250.00")
    for seq, month in enumerate(month_starts(cfg.start, cfg.end), start=1):
        month_entries = sorted(
            by_month.get(month, []), key=lambda e: (e.booking_date, e.kind, e.end_to_end_id or "")
        )
        tree = _statement(month, seq, month_entries, balance)
        for e in month_entries:
            balance += e.amount if e.credit else -e.amount
        path = out / f"camt053_{OWN_IBAN}_{month:%Y-%m}.xml"
        with path.open("wb") as fh:  # binary: same LF line endings on Windows and Linux
            tree.write(fh, encoding="utf-8", xml_declaration=True)
        paths.append(path)

    resend_month = "2025-03"
    original = out / f"camt053_{OWN_IBAN}_{resend_month}.xml"
    if original.exists():
        resend = out / f"camt053_{OWN_IBAN}_{resend_month}_KORREKTUR.xml"
        shutil.copyfile(original, resend)
        paths.append(resend)
        defects.add(
            "bank",
            f"The statement for {resend_month} was delivered twice "
            f"({resend.name}): same MsgId, identical entries. Loading both "
            "doubles that month's income.",
        )
    return paths
