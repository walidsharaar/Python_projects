"""Flatten ISO 20022 camt.053 bank statements into rows for the raw layer.

One row per booked entry (<Ntry>) and one row per statement header. Every value stays text,
exactly as the bank sent it; typing and sign handling happen later in dbt staging.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path

NS = {"c": "urn:iso:std:iso:20022:tech:xsd:camt.053.001.08"}


def _text(node: ET.Element | None, path: str) -> str | None:
    if node is None:
        return None
    value = node.findtext(path, namespaces=NS)
    return value.strip() if value is not None else None


def _balance(stmt: ET.Element, code: str) -> tuple[str | None, str | None]:
    for bal in stmt.iterfind("c:Bal", NS):
        if _text(bal, "c:Tp/c:CdOrPrtry/c:Cd") == code:
            return _text(bal, "c:Amt"), _text(bal, "c:CdtDbtInd")
    return None, None


def parse(path: Path) -> tuple[list[dict], list[dict]]:
    """Return (statements, entries) for one camt.053 file."""
    root = ET.parse(path).getroot()
    msg_id = _text(root, "c:BkToCstmrStmt/c:GrpHdr/c:MsgId")
    statements: list[dict] = []
    entries: list[dict] = []

    for stmt in root.iterfind("c:BkToCstmrStmt/c:Stmt", NS):
        stmt_id = _text(stmt, "c:Id")
        opening, opening_ind = _balance(stmt, "OPBD")
        closing, closing_ind = _balance(stmt, "CLBD")
        statements.append(
            {
                "msg_id": msg_id,
                "statement_id": stmt_id,
                "sequence_number": _text(stmt, "c:ElctrncSeqNb"),
                "created_at": _text(stmt, "c:CreDtTm"),
                "from_ts": _text(stmt, "c:FrToDt/c:FrDtTm"),
                "to_ts": _text(stmt, "c:FrToDt/c:ToDtTm"),
                "account_iban": _text(stmt, "c:Acct/c:Id/c:IBAN"),
                "currency": _text(stmt, "c:Acct/c:Ccy"),
                "opening_balance": opening,
                "opening_balance_ind": opening_ind,
                "closing_balance": closing,
                "closing_balance_ind": closing_ind,
                "declared_entry_count": _text(stmt, "c:TxsSummry/c:TtlNtries/c:NbOfNtries"),
                "declared_net_amount": _text(stmt, "c:TxsSummry/c:TtlNtries/c:TtlNetNtry/c:Amt"),
                "declared_net_ind": _text(stmt, "c:TxsSummry/c:TtlNtries/c:TtlNetNtry/c:CdtDbtInd"),
            }
        )

        for ntry in stmt.iterfind("c:Ntry", NS):
            amt = ntry.find("c:Amt", NS)
            tx = ntry.find("c:NtryDtls/c:TxDtls", NS)
            entries.append(
                {
                    "msg_id": msg_id,
                    "statement_id": stmt_id,
                    "entry_ref": _text(ntry, "c:NtryRef"),
                    "bank_ref": _text(ntry, "c:AcctSvcrRef"),
                    "amount": amt.text.strip() if amt is not None and amt.text else None,
                    "currency": amt.get("Ccy") if amt is not None else None,
                    "credit_debit": _text(ntry, "c:CdtDbtInd"),
                    "reversal": _text(ntry, "c:RvslInd"),
                    "status": _text(ntry, "c:Sts/c:Cd"),
                    "booking_date": _text(ntry, "c:BookgDt/c:Dt"),
                    "value_date": _text(ntry, "c:ValDt/c:Dt"),
                    "domain_code": _text(ntry, "c:BkTxCd/c:Domn/c:Cd"),
                    "family_code": _text(ntry, "c:BkTxCd/c:Domn/c:Fmly/c:Cd"),
                    "sub_family_code": _text(ntry, "c:BkTxCd/c:Domn/c:Fmly/c:SubFmlyCd"),
                    "end_to_end_id": _text(tx, "c:Refs/c:EndToEndId"),
                    "mandate_id": _text(tx, "c:Refs/c:MndtId"),
                    "debtor_name": _text(tx, "c:RltdPties/c:Dbtr/c:Pty/c:Nm"),
                    "debtor_iban": _text(tx, "c:RltdPties/c:DbtrAcct/c:Id/c:IBAN"),
                    "remittance_info": _text(tx, "c:RmtInf/c:Ustrd"),
                    "return_reason_code": _text(tx, "c:RtrInf/c:Rsn/c:Cd"),
                    "return_info": _text(tx, "c:RtrInf/c:AddtlInf"),
                }
            )
    return statements, entries


def iter_entries(paths: list[Path]) -> Iterator[tuple[Path, list[dict], list[dict]]]:
    for path in paths:
        statements, entries = parse(path)
        yield path, statements, entries
