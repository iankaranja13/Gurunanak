"""python manage.py resolver_accuracy — precision/recall of the resolver on the planted duplicates. Owner: Ian."""

from django.core.management.base import BaseCommand

from identity.accuracy import evaluate


class Command(BaseCommand):
    help = "Print resolver precision/recall (strict and lenient) against the seed's planted duplicates."

    def add_arguments(self, parser):
        parser.add_argument("--json", dest="as_json", action="store_true", help="Print the full JSON report.")

    def handle(self, *args, as_json: bool = False, **options):
        report = evaluate()
        if as_json or not report.get("available"):
            import json as _json

            self.stdout.write(_json.dumps(report, indent=2))
            return
        self.stdout.write(
            f"Planted pairs: {report['planted_pairs']} (hold-out {report['holdout_pairs']}), "
            f"pairs compared: {report['pairs_compared']}, bands: {report['per_band_counts']}"
        )
        for view in ("strict", "lenient"):
            r = report[view]
            a = r["all"]
            self.stdout.write(
                f"{view:8} precision {a['precision']:.2f}  recall {a['recall']:.2f}  F1 {a['f1']:.2f}  "
                f"(TP {a['true_positives']}, FP {a['false_positives']}, FN {a['false_negatives']})  "
                f"hold-out recall {r['holdout']['recall']}"
            )
            for kind in ("false_positives", "false_negatives"):
                for p in r[kind]:
                    self.stdout.write(
                        f"   {kind[:-1].replace('_', ' ')}: {p['a']} / {p['b']} {p['score']} {p['reasons']}"
                    )
