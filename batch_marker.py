import os, time, json, pathlib, requests
import config
from logger import setup_logger

# Initialize logger
logger = setup_logger()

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
        "max_pages": "300",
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
    msg = f"Submitted {pdf_path.name}, job_id: {j.get('id', 'N/A')}"
    print(msg)
    logger.info(msg)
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
            msg = f"POLL_FAIL {check_url}: {e}"
            print(msg)
            logger.error(msg)



def write_output(meta, out_base):
    # For marker, markdown lives under top-level fields when complete.
    md = meta.get("markdown") or meta.get("md") or ""
    if not md:
        # Some jobs return a list of pages; join if present.
        pages = meta.get("pages") or []
        md = "\n\n".join(p.get("markdown","") for p in pages)
    (OUT_DIR / f"{out_base}.md").write_text(md, encoding="utf-8")



def main():
    # Search recursively for PDFs in subdirectories
    pdfs = sorted([p for p in IN_DIR.glob("**/*.pdf")])
    total = len(pdfs)
    msg = f"Found {total} PDF files to process"
    print(msg)
    logger.info(msg)
    print()
    logger.info("")  # Empty line for readability
    if not pdfs:
        msg = f"No PDFs found in {IN_DIR}"
        print(msg)
        logger.warning(msg)
        return
    
    in_flight = []
    i = 0
    results = []
    last_progress_time = time.time()

    while i < len(pdfs) or in_flight:
        # Submit new jobs up to MAX_IN_FLIGHT
        while i < len(pdfs) and len(in_flight) < MAX_IN_FLIGHT:
            pdf = pdfs[i]
            file_size_mb = pdf.stat().st_size / (1024 * 1024)
            try:
                msg = f"[{i+1}/{total}] Submitting: {pdf.name} ({file_size_mb:.1f} MB)"
                print(msg)
                logger.info(msg)
                check_url, job_id = submit(pdf)
                in_flight.append((pdf, check_url, job_id))
            except requests.exceptions.HTTPError as e:
                if e.response and e.response.status_code == 413:
                    msg = f"✗ [{i+1}/{total}] SKIPPED (File too large): {pdf.name} ({file_size_mb:.1f} MB)"
                    print(msg)
                    logger.warning(msg)
                    results.append(("SKIP", pdf.name, "File too large (413 Payload Too Large)"))
                else:
                    msg = f"✗ [{i+1}/{total}] SUBMIT_FAIL {pdf.name}: {e}"
                    print(msg)
                    logger.error(msg)
                    results.append(("FAIL", pdf.name, str(e)))
            except Exception as e:
                msg = f"✗ [{i+1}/{total}] SUBMIT_FAIL {pdf.name}: {e}"
                print(msg)
                logger.error(msg)
                results.append(("FAIL", pdf.name, str(e)))
            i += 1    

        # Poll current jobs
        new_flight = []
        completed_this_round = 0
        for pdf, check_url, job_id in in_flight:
            try:
                meta = requests.get(check_url, headers={"X-API-Key": KEY}, timeout=60).json()
                status = meta.get("status")
                if status == "complete":
                    out_name = pdf.stem
                    write_output(meta, out_name)
                    completed_this_round += 1
                    results.append(("OK", pdf.name))
                    ok_count = sum(1 for r in results if r[0]=="OK")
                    msg = f"✓ [{ok_count}/{total}] Completed: {pdf.name}"
                    print(msg)
                    logger.info(msg)
                elif status in ("error","failed"):
                    msg = f"✗ Failed: {pdf.name} - {status}"
                    print(msg)
                    logger.error(msg)
                    results.append(("FAIL", pdf.name, meta))
                else:
                    new_flight.append((pdf, check_url, job_id))
            except Exception as e:
                # Keep polling on transient errors
                msg = f"⚠ Poll error for {pdf.name}: {e}"
                print(msg)
                logger.warning(msg)
                new_flight.append((pdf, check_url, job_id))
        in_flight = new_flight
        
        # Show progress summary periodically
        current_time = time.time()
        if current_time - last_progress_time >= 5 or completed_this_round > 0:
            submitted = i
            completed = sum(1 for r in results if r[0]=="OK")
            failed = sum(1 for r in results if r[0]=="FAIL")
            skipped = sum(1 for r in results if r[0]=="SKIP")
            processing = len(in_flight)
            pct = (completed / total * 100) if total > 0 else 0
            print()
            logger.info("")
            msg = f"📊 Progress: {completed}/{total} completed ({pct:.1f}%) | " \
                  f"{submitted}/{total} submitted | {processing} processing | {failed} failed | {skipped} skipped"
            print(msg)
            logger.info(msg)
            print()
            logger.info("")
            last_progress_time = current_time
        
        if in_flight:
            time.sleep(POLL_SEC)

    # Summary
    ok = sum(1 for r in results if r[0]=="OK")
    fail = [r for r in results if r[0]=="FAIL"]
    skipped = [r for r in results if r[0]=="SKIP"]
    print()
    logger.info("")
    print("="*60)
    logger.info("="*60)
    msg = f"Done. OK={ok}, FAIL={len(fail)}, SKIPPED={len(skipped)}"
    print(msg)
    logger.info(msg)
    print("="*60)
    logger.info("="*60)
    if skipped:
        print()
        logger.info("")
        msg = "Skipped files (too large):"
        print(msg)
        logger.info(msg)
        for r in skipped:
            _, name, reason = r
            msg = f"  - {name}: {reason}"
            print(msg)
            logger.info(msg)
    if fail:
        print()
        logger.info("")
        msg = "Failed files:"
        print(msg)
        logger.info(msg)
        for r in fail:
            if len(r) > 2:
                _, name, meta = r
                msg = f"  - {name}: {str(meta)[:200]}"
                print(msg)
                logger.error(msg)
            else:
                _, name = r
                msg = f"  - {name}"
                print(msg)
                logger.error(msg)





if __name__ == "__main__":
    main()
