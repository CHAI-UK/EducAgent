from pathlib import Path
import unittest

from educagent_sdk import load_content_pack
from educagent_sdk.causal_scene import (
    OpenRecords, RunIntervention, SelectHypothesis, SubmitPrediction,
    SubmitRevision, apply_scene_action, initial_scene_snapshot,
)
from educagent_sdk.evaluation import CausalSceneEvidence, evaluate_causal_scene
from educagent_sdk.umbrella_simulation import public_simulation_view


class UmbrellaComparisonTest(unittest.TestCase):
    def test_two_models_fit_and_the_graph_remains_a_separate_task(self):
        content = Path(__file__).resolve().parents[1] / "content"
        for profile in ("general", "medical"):
            with self.subTest(profile=profile):
                pack = load_content_pack(content / f"foundation_{profile}_course_1_8_0.json")
                scene = next(scene for scene in pack.causal_scenes if scene.simulation)
                snapshot = initial_scene_snapshot(scene)

                def act(action):
                    nonlocal snapshot
                    snapshot = apply_scene_action(scene, snapshot, action, input_revision=snapshot.revision)
                    return public_simulation_view(scene, snapshot)

                self.assertEqual(act(OpenRecords())["intervention_comparison"], [])
                for hypothesis in ("umbrella-causes-wet", "wet-causes-umbrella"):
                    act(SelectHypothesis(hypothesis_id=hypothesis))
                    act(SubmitPrediction(prediction_id="wet-pavement-unchanged"))
                    result = act(RunIntervention(intervention_action_id=scene.intervention.action_id))
                    if hypothesis == "umbrella-causes-wet":
                        self.assertEqual(result["intervention_comparison"], [])
                        self.assertIsNone(result["reference_assumptions"])

                self.assertEqual(len(result["runs"]), 2)
                self.assertEqual({row["hypothesis_id"]: (row["wet_pct"], row["matches_reference"])
                                  for row in result["intervention_comparison"]}, {
                    "rain-common-cause": (40.0, True),
                    "wet-causes-umbrella": (40.0, True),
                    "umbrella-causes-wet": (100.0, False),
                })
                self.assertIsNotNone(result["reference_assumptions"])
                act(SubmitRevision(edges=scene.assessment.accepted_edges,
                                   reflection="Both models are compatible with the experiment."))
                self.assertEqual(snapshot.phase, "revision")
                self.assertEqual(len(snapshot.simulation_runs), 2)
                activity = next(activity for activity in pack.activities if activity.causal_scene_id == scene.scene_id)
                evidence = CausalSceneEvidence(
                    activity_id=activity.activity_id, scene_id=scene.scene_id,
                    scene_revision=snapshot.revision, edges=snapshot.graph_edges,
                    prediction_id=snapshot.prediction_id,
                    intervention_action_id=snapshot.intervention_action_id,
                )
                self.assertTrue(evaluate_causal_scene(pack, evidence).accepted)
                reverse_graph = evidence.model_copy(update={"edges": snapshot.simulation_runs[-1].hypothesis_edges})
                self.assertFalse(evaluate_causal_scene(pack, reverse_graph).accepted)
