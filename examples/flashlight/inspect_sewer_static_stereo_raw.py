"""Read-only independent dataset audit and optional HTML browser generation."""
import argparse
import json
import sewer_stereo_raw as stereo

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root")
    parser.add_argument("--write-browser", action="store_true")
    args = parser.parse_args()
    result = stereo.audit_dataset(args.root)
    if args.write_browser:
        result["browser"] = str(stereo.write_browser(args.root))
    print(json.dumps(result, indent=2, sort_keys=True))
