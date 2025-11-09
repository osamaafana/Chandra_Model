import os, time, json, pathlib, requests
import config

API = config.API
KEY = config.KEY
IN_DIR = config.IN_DIR
OUT_DIR = config.OUT_DIR
MAX_IN_FLIGHT = config.MAX_IN_FLIGHT
POLL_SEC = config.POLL_SEC

def submit(pdf_path):
    files = {"file": (pdf_path.name, open(pdf_path, "rb"), "application/pdf")}
    data = {
        "output_format": "markdown",
        "mode": "accurate",
        "use_llm": "true",
        "force_ocr": "false",              # set "true" if scanned images
        "max_pages": "200",
        "langs": "ar",                  # edit to your languages
        "format_lines": "false",
        "paginate": "true",
        "strip_existing_ocr": "false",
        "disable_image_extraction": "false",
        "disable_ocr_math": "false",
        "skip_cache": "false",
        "save_checkpoint": "false"
    }
    r = requests.post(API, headers={"X-API-Key": KEY}, files=files, data=data, timeout=600)
    r.raise_for_status()
    j = r.json()
    print(f"Submitted {pdf_path.name}, job_id: {j.get('id', 'N/A')}")
    return j["request_check_url"], j.get("id", pdf_path.name)


def poll(check_url):
    while True:
        try:
            j = requests.get(check_url, headers={"X-API-Key": KEY}, timeout=60).json()
            s = j.get("status")
            if s == "complete":
                return j
            if s in ("error","failed"):
                raise RuntimeError(j)
            time.sleep(POLL_SEC)
        except Exception as e:
            print(f"POLL_FAIL {check_url}: {e}")



def write_output(meta, out_base):
    # For marker, markdown lives under top-level fields when complete.
    md = meta.get("markdown") or meta.get("md") or ""
    if not md:
        # Some jobs return a list of pages; join if present.
        pages = meta.get("pages") or []
        md = "\n\n".join(p.get("markdown","") for p in pages)
    (OUT_DIR / f"{out_base}.md").write_text(md, encoding="utf-8")



def main():
    pdfs = sorted([p for p in IN_DIR.glob("*.pdf")])
    in_flight = []
    i = 0
    results = []

    while i < len(pdfs) or in_flight:
        while i < len(pdfs) and len(in_flight) < MAX_IN_FLIGHT:
            pdf = pdfs[i]
            try:
                check_utl, job_ib = submit(pdf)
            except Exception as e:
                print(f"SUBMIT_FAIL {pdf.name}: {e}")

            i += 1    

             # Poll current jobs
        new_flight = []
        for pdf, check_url, job_id in in_flight:
            try:
                meta = requests.get(check_url, headers={"X-API-Key": KEY}, timeout=60).json()
                status = meta.get("status")
                if status == "complete":
                    out_name = pdf.stem
                    write_output(meta, out_name)
                    results.append(("OK", pdf.name))
                elif status in ("error","failed"):
                    results.append(("FAIL", pdf.name, meta))
                else:
                    new_flight.append((pdf, check_url, job_id))
            except Exception as e:
                # Keep polling on transient errors
                new_flight.append((pdf, check_url, job_id))
        in_flight = new_flight
        time.sleep(POLL_SEC)

         # Summary
        ok = sum(1 for r in results if r[0]=="OK")
        fail = [r for r in results if r[0]!="OK"]
        print(f"Done. OK={ok}, FAIL={len(fail)}")
        for _,name,meta in fail:
            print("FAILED:", name, json.dumps(meta)[:500])
        return





if __name__ == "__main__":
    main()
