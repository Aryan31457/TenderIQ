import argparse
import sys
import os
from master_scraper import MasterScraper

def main():
    parser = argparse.ArgumentParser(
        description="🇮🇳 India Tender Portals: Master Data Scraper CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # 1. List all 53 portals cataloged from the Excel sheet
  python master_cli.py list

  # 2. View summary of architectural patterns
  python master_cli.py patterns

  # 3. Search for portals by keyword (e.g. maharashtra, railway, coal)
  python master_cli.py search maharashtra

  # 4. Scrape active tenders from a specific portal (e.g. Maharashtra GePNIC)
  python master_cli.py scrape --portal state_maharashtra --limit 10

  # 5. Scrape with deep nested specifications
  python master_cli.py scrape --portal central_cppp_etenders_central_psus_and_autonomous_bodies --limit 5 --deep

  # 6. Batch scrape top portals of a specific pattern
  python master_cli.py batch --pattern NIC_GePNIC --max-portals 3 --limit 5
        """
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Command: list
    subparsers.add_parser("list", help="List all cataloged portals")

    # Command: patterns
    subparsers.add_parser("patterns", help="Show portal counts grouped by architectural pattern")

    # Command: search
    search_p = subparsers.add_parser("search", help="Search portals by keyword")
    search_p.add_argument("query", help="Keyword to search in portal name, state, or pattern")

    # Command: scrape
    scrape_p = subparsers.add_parser("scrape", help="Scrape tenders from a single portal")
    scrape_p.add_argument("--portal", "-p", required=True, help="Portal ID or name keyword")
    scrape_p.add_argument("--limit", "-l", type=int, default=10, help="Maximum tenders to extract (default: 10)")
    scrape_p.add_argument("--pages", type=int, default=0, help="Maximum pages to paginate (0 for unlimited)")
    scrape_p.add_argument("--deep", action="store_true", help="Extract deep nested tender specifications")
    scrape_p.add_argument("--download-docs", action="store_true", help="Download attached NIT & BOQ documents")

    # Command: batch
    batch_p = subparsers.add_parser("batch", help="Batch scrape portals belonging to an architectural pattern")
    batch_p.add_argument("--pattern", required=True, help="Pattern name (e.g. NIC_GePNIC, GeM_Marketplace, Karnataka_KPPP)")
    batch_p.add_argument("--max-portals", type=int, default=3, help="Max portals to scrape in batch")
    batch_p.add_argument("--limit", type=int, default=10, help="Limit of tenders per portal")
    batch_p.add_argument("--deep", action="store_true", help="Extract deep specifications")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    ms = MasterScraper()

    if args.command == "list":
        portals = ms.registry.get_all()
        print(f"\nTotal Portals Cataloged: {len(portals)}\n" + "=" * 80)
        for i, p in enumerate(portals, 1):
            print(f"[{i:2d}] ID: {p['id']}")
            print(f"     Name: {p['name']} | Type: {p['type']} | Pattern: {p['pattern']}")
            print(f"     URL:  {p['url']}\n")

    elif args.command == "patterns":
        patterns = ms.registry.list_patterns()
        print("\nArchitectural Patterns Distribution:\n" + "=" * 50)
        for pat, count in patterns.items():
            print(f" • {pat:<30}: {count:2d} portals")
        print("=" * 50)

    elif args.command == "search":
        matches = ms.registry.search(args.query)
        print(f"\nFound {len(matches)} matching portals for '{args.query}':\n" + "=" * 60)
        for p in matches:
            print(f" • ID: {p['id']}")
            print(f"   Name: {p['name']} ({p['type']})")
            print(f"   Pattern: {p['pattern']}")
            print(f"   URL: {p['url']}\n")

    elif args.command == "scrape":
        print(f"\n[MASTER_CLI] Starting scrape for portal: {args.portal}")
        print(f"Settings: Limit={args.limit}, Deep={args.deep}, DownloadDocs={args.download_docs}\n")
        results = ms.scrape_portal(
            args.portal,
            limit=args.limit,
            max_pages=args.pages,
            extract_deep=args.deep,
            download_docs=args.download_docs
        )
        print(f"\n[MASTER_CLI] Extracted {len(results)} tenders successfully!")
        if results:
            paths = ms.export_results(results, prefix=f"scrape_{args.portal}")
            print(f"Exports generated:")
            for fmt, path in paths.items():
                print(f" • {fmt.upper()}: {path}")

    elif args.command == "batch":
        print(f"\n[MASTER_CLI] Starting batch scrape for pattern: {args.pattern}")
        results = ms.scrape_pattern(
            args.pattern,
            max_portals=args.max_portals,
            limit_per_portal=args.limit,
            extract_deep=args.deep
        )
        print(f"\n[MASTER_CLI] Total batch tenders collected: {len(results)}")
        if results:
            paths = ms.export_results(results, prefix=f"batch_{args.pattern}")
            print(f"Batch exports generated:")
            for fmt, path in paths.items():
                print(f" • {fmt.upper()}: {path}")

if __name__ == "__main__":
    main()
