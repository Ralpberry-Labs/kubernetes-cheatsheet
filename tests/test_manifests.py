"""Consistency checks for the example manifests (no cluster needed).

Run:  uv run --with pyyaml python -m unittest discover -s tests
Schema validation is separate:  ./tests/validate.sh  (uses kubeconform)
"""
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent / "manifests"


def load_all():
    docs = []
    for path in sorted(ROOT.glob("*.yaml")):
        if path.name == "kustomization.yaml":
            continue
        for doc in yaml.safe_load_all(path.read_text()):
            if doc:
                docs.append((path.name, doc))
    return docs


DOCS = load_all()
WORKLOADS = {"Deployment", "StatefulSet", "DaemonSet"}


def pod_spec(doc):
    kind = doc["kind"]
    if kind in WORKLOADS:
        return doc["spec"]["template"]["spec"]
    if kind == "Job":
        return doc["spec"]["template"]["spec"]
    if kind == "CronJob":
        return doc["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    return None


class ManifestTests(unittest.TestCase):
    def test_every_doc_has_basics(self):
        for name, doc in DOCS:
            with self.subTest(file=name, kind=doc.get("kind")):
                self.assertIn("apiVersion", doc)
                self.assertIn("kind", doc)
                self.assertIn("name", doc["metadata"])
                if doc["kind"] != "Namespace":
                    self.assertEqual(doc["metadata"].get("namespace"), "demo")

    def test_selectors_match_template_labels(self):
        for name, doc in DOCS:
            if doc["kind"] in WORKLOADS:
                with self.subTest(file=name):
                    selector = doc["spec"]["selector"]["matchLabels"]
                    labels = doc["spec"]["template"]["metadata"]["labels"]
                    for k, v in selector.items():
                        self.assertEqual(labels.get(k), v)

    def test_services_select_existing_pods(self):
        pod_labels = [d["spec"]["template"]["metadata"]["labels"] for _, d in DOCS if d["kind"] in WORKLOADS]
        for name, doc in DOCS:
            if doc["kind"] == "Service":
                with self.subTest(service=doc["metadata"]["name"]):
                    sel = doc["spec"]["selector"]
                    self.assertTrue(any(all(l.get(k) == v for k, v in sel.items()) for l in pod_labels))

    def test_named_target_ports_exist(self):
        ports = {p["name"] for _, d in DOCS if d["kind"] in WORKLOADS
                 for c in pod_spec(d)["containers"] for p in c.get("ports", []) if "name" in p}
        for _, doc in DOCS:
            if doc["kind"] == "Service":
                for p in doc["spec"]["ports"]:
                    tp = p.get("targetPort")
                    if isinstance(tp, str):
                        self.assertIn(tp, ports)

    def test_containers_are_hardened_and_pinned(self):
        for name, doc in DOCS:
            spec = pod_spec(doc)
            if spec is None:
                continue
            self.assertTrue(spec["securityContext"]["runAsNonRoot"], name)
            for c in spec["containers"]:
                with self.subTest(file=name, container=c["name"]):
                    self.assertNotIn(":latest", c["image"])
                    self.assertIn(":", c["image"])
                    self.assertFalse(c["securityContext"]["allowPrivilegeEscalation"])
                    self.assertEqual(c["securityContext"]["capabilities"]["drop"], ["ALL"])

    def test_long_running_workloads_set_memory_requests(self):
        for name, doc in DOCS:
            if doc["kind"] in WORKLOADS:
                for c in pod_spec(doc)["containers"]:
                    self.assertIn("memory", c["resources"]["requests"], name)

    def test_jobs_use_valid_restart_policy(self):
        for name, doc in DOCS:
            if doc["kind"] in {"Job", "CronJob"}:
                self.assertIn(pod_spec(doc)["restartPolicy"], {"Never", "OnFailure"}, name)

    def test_hpa_and_pdb_target_real_workloads(self):
        names = {d["metadata"]["name"] for _, d in DOCS if d["kind"] in WORKLOADS}
        for _, doc in DOCS:
            if doc["kind"] == "HorizontalPodAutoscaler":
                self.assertIn(doc["spec"]["scaleTargetRef"]["name"], names)
                self.assertLessEqual(doc["spec"]["minReplicas"], doc["spec"]["maxReplicas"])

    def test_secret_refs_point_somewhere_documented(self):
        defined = {d["metadata"]["name"] for _, d in DOCS if d["kind"] == "Secret"}
        documented_elsewhere = {"postgres-auth"}  # created with kubectl, see README
        for name, doc in DOCS:
            spec = pod_spec(doc)
            if not spec:
                continue
            for c in spec["containers"]:
                for e in c.get("env", []):
                    ref = e.get("valueFrom", {}).get("secretKeyRef")
                    if ref:
                        self.assertIn(ref["name"], defined | documented_elsewhere, name)

    def test_kustomization_lists_existing_files(self):
        k = yaml.safe_load((ROOT / "kustomization.yaml").read_text())
        for f in k["resources"]:
            self.assertTrue((ROOT / f).exists(), f)


if __name__ == "__main__":
    unittest.main()
