"""Validación estructural de procedencia histórica, no certificación jurídica."""
import re
from fastapi import HTTPException


def validate_historical_provenance(manifest, package, source_url):
    def reject():
        raise HTTPException(422, "Procedencia histórica incompatible.")
    if not isinstance(manifest, dict):
        reject()
    for key in ("original_sha256", "segment_sha256", "derived_sha256"):
        if not isinstance(manifest.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", manifest[key]):
            reject()
    if (manifest.get("derived_sha256") != package["sha256"]
        or manifest.get("instrument_number") != package["instrument_number"]
        or package["instrument_type"] != "ley"
        or manifest.get("source_url") != source_url
        or not source_url.startswith("https://memoriahistorica.senadord.gob.do/server/api/core/bitstreams/")
        or manifest.get("review_required") is not True
        or any(manifest.get(k) is not False for k in ("official_source_verified", "instrument_identity_verified", "vigency_verified", "document_stored"))):
        reject()
    a,b = manifest.get("original_start_page"),manifest.get("original_end_page")
    count = package["page_count"]
    rows = manifest.get("pages")
    if (type(a) is not int or type(b) is not int or a < 1 or b-a+1 != count
        or manifest.get("page_count") != count or not isinstance(rows,list) or len(rows) != count):
        reject()
    if any(not isinstance(row,dict) or row.get("page") != i or row.get("original_page") != a+i-1 for i,row in enumerate(rows,1)):
        reject()
    if not isinstance(manifest.get("gazette_candidate"),str) or not re.fullmatch(r"[0-9]+",manifest["gazette_candidate"]):
        reject()
    return {"institution":"Senado de la República Dominicana", "source_url":source_url,
            "gazette_candidate":manifest["gazette_candidate"], "original_sha256":manifest["original_sha256"],
            "segment_sha256":manifest["segment_sha256"], "derived_sha256":manifest["derived_sha256"],
            "original_start_page":a,"original_end_page":b,"page_count":count,
            "page_mapping":[{"page":i,"original_page":a+i-1} for i in range(1,count+1)],
            "extraction_methods":[p["extraction_method"] for p in package["pages"]],
            "review_required":True,"official_source_verified":False,"instrument_identity_verified":False,"vigency_verified":False}
