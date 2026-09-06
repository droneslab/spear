import os
import hashlib
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest


ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "editor" / "ue5.5.4-patches" / (
    "0001-spear-renderer-current-pre-exposure-hook.patch")
PLUGIN_DIR = ROOT / "cpp" / "unreal_plugins" / "SpUnrealTypes" / "Source" / "SpUnrealTypes"
LATCH = PLUGIN_DIR / "SpRendererPreExposureLatch.h"
COMPONENT_HEADER = PLUGIN_DIR / "SpSceneCaptureComponent2D.h"
COMPONENT_SOURCE = PLUGIN_DIR / "SpSceneCaptureComponent2D.cpp"
README = PATCH.parent / "README.md"


class UE55RendererPreExposureContractTest(unittest.TestCase):
    def test_patch_has_exact_scalar_hook_and_both_ordered_call_sites(self):
        text = PATCH.read_text(encoding="utf-8")
        self.assertIn(
            "const FSceneView& InView, float RendererCurrentPreExposure", text)
        self.assertIn("SPEAR_UE55_RENDERER_CURRENT_PRE_EXPOSURE_HOOK 1", text)
        self.assertNotIn("FViewInfo& InView", text)

        for path in (
                "Renderer/Private/SceneVisibility.cpp",
                "Renderer/Private/MobileShadingRenderer.cpp"):
            section = text.split(f"diff --git a/Engine/Source/Runtime/{path}", 1)[1]
            next_diff = section.find("\ndiff --git ")
            if next_diff >= 0:
                section = section[:next_diff]
            update = section.index("View.UpdatePreExposure();")
            callback = section.index(
                "PostUpdatePreExposure_RenderThread(GraphBuilder, View, View.PreExposure)")
            init = section.index("View.InitRHIResources();")
            self.assertLess(update, callback)
            self.assertLess(callback, init)
        self.assertEqual(text.count(
            "PostUpdatePreExposure_RenderThread(GraphBuilder, View, View.PreExposure)"), 2)
        self.assertIn("GetSceneCaptureViewSubmissionIdentity() const", text)
        self.assertIn("SetSceneCaptureViewSubmissionIdentity(", text)
        self.assertIn(
            "ViewSubmissionIdentity != 0 && SceneRenderer->Views.Num() == 1", text)

    def test_shared_target_and_multiview_paths_require_exact_immutable_submission(self):
        header = COMPONENT_HEADER.read_text(encoding="utf-8")
        source = COMPONENT_SOURCE.read_text(encoding="utf-8")
        callback = source.split(
            "void FSpSceneViewExtensionBase::PostUpdatePreExposure_RenderThread", 1
        )[1].split("void FSpSceneViewExtensionBase::PostRenderViewFamily", 1)[0]
        self.assertIn("GetSceneCaptureViewSubmissionIdentity", callback)
        self.assertIn("armed_view_submission_identity_", callback)
        self.assertNotIn("capture_render_target_", callback)
        self.assertIn("GetSceneCaptureViewSubmissionIdentity() const override", header)

        prepare = source.split(
            "void USpSceneCaptureComponent2D::PrepareCLIDCapture", 1)[1].split(
                "float USpSceneCaptureComponent2D::GetRuntimeFOVAngle", 1)[0]
        self.assertIn("GNextSpViewSubmissionIdentity.fetch_add", prepare)
        self.assertIn("armViewSubmissionIdentity_GameThread", prepare)
        self.assertIn("renderer_pre_exposure_latch_.arm_GameThread", prepare)

        patch = PATCH.read_text(encoding="utf-8")
        binding = patch.split(
            "diff --git a/Engine/Source/Runtime/Renderer/Private/SceneCaptureRendering.cpp",
            1)[1].split("diff --git a/Engine/Source/Runtime/Renderer/Private/SceneVisibility.cpp", 1)[0]
        self.assertNotIn("RenderTarget", binding)
        self.assertIn("SceneRenderer->Views.Num() == 1", binding)

    def test_plugin_is_version_pinned_and_has_no_renderer_private_dependency(self):
        header = COMPONENT_HEADER.read_text(encoding="utf-8")
        source = COMPONENT_SOURCE.read_text(encoding="utf-8")
        self.assertIn("ENGINE_PATCH_VERSION != 4", header)
        self.assertIn("#ifndef SPEAR_UE55_RENDERER_CURRENT_PRE_EXPOSURE_HOOK", header)
        self.assertIn("PostUpdatePreExposure_RenderThread", header)
        self.assertNotIn("Renderer/Private", header + source)
        self.assertNotIn("SceneRendering.h", header + source)

    def test_exact_local_base_hashes_and_patch_dry_run(self):
        engine = Path(os.environ.get(
            "UE55_ROOT", "/home/yashturkar/Linux_Unreal_Engine_5.5.4"))
        if not engine.is_dir():
            self.skipTest("pinned local UE 5.5.4 source is unavailable")
        expected = {
            "Engine/Source/Runtime/Engine/Public/SceneViewExtension.h":
                "b75e9d03aaa9c74bc0986ebac4e6beafda1612475bbb95a895446b05c80de8e0",
            "Engine/Source/Runtime/Engine/Public/SceneView.h":
                "ee22d3fcf1a9698d87d83d7aa6381a730a1d7e40d93c2e7304638d5a7f75e2e6",
            "Engine/Source/Runtime/Engine/Classes/Components/SceneCaptureComponent.h":
                "3fb000d4473d434f1d61080da331733ecd7f2a3b69381e859b73be6210803320",
            "Engine/Source/Runtime/Renderer/Private/SceneCaptureRendering.cpp":
                "5ee76afc4793f4fb0f5e6151512a3f1810dacb9965e131954a887591394b6078",
            "Engine/Source/Runtime/Renderer/Private/SceneVisibility.cpp":
                "4f546dd4980504cf93ba6cc7f631d240dced375cab3e749f363792ea166483e2",
            "Engine/Source/Runtime/Renderer/Private/MobileShadingRenderer.cpp":
                "0215104da999fe98e41e76e0f4b1828b4dd862f617a8f33ab96f18d12c38cf5d",
        }
        for relative, digest in expected.items():
            self.assertEqual(hashlib.sha256((engine / relative).read_bytes()).hexdigest(), digest)
        build_version = (engine / "Engine/Build/Build.version").read_text(
            encoding="utf-8")
        self.assertIn('"Changelist": 40574608', build_version)
        self.assertIn('"BranchName": "++UE5+Release-5.5"', build_version)
        with PATCH.open("rb") as patch_stream:
            subprocess.run(
                ["patch", "--dry-run", "--fuzz=0", "-p1", "-d", str(engine)],
                stdin=patch_stream, check=True, capture_output=True)

    def test_production_read_pixel_invariant_is_configured_reflected_and_validated(self):
        header = COMPONENT_HEADER.read_text(encoding="utf-8")
        source = COMPONENT_SOURCE.read_text(encoding="utf-8")
        configure = source.split(
            "void USpSceneCaptureComponent2D::ConfigureCLIDRawLinearCapture", 1
        )[1].split("void USpSceneCaptureComponent2D::PrepareCLIDCapture", 1)[0]
        prepare = source.split(
            "void USpSceneCaptureComponent2D::PrepareCLIDCapture", 1
        )[1].split("uint64 USpSceneCaptureComponent2D::GetSceneCaptureViewSubmissionIdentity", 1)[0]
        configuration = source.split(
            "bool USpSceneCaptureComponent2D::GetRuntimeCLIDRawConfigurationValid", 1
        )[1].split("bool USpSceneCaptureComponent2D::GetRuntimeReadPixelData", 1)[0]
        self.assertIn("bReadPixelData = true", configure)
        self.assertIn("SP_ASSERT(bReadPixelData)", prepare)
        self.assertIn("bReadPixelData &&", configuration)
        self.assertIn("bool GetRuntimeReadPixelData();", header)
        self.assertIn(
            "bool USpSceneCaptureComponent2D::GetRuntimeReadPixelData()", source)

    def test_pre_exposure_disablement_uses_effective_capture_show_flag(self):
        source = COMPONENT_SOURCE.read_text(encoding="utf-8")
        configure = source.split(
            "void USpSceneCaptureComponent2D::ConfigureCLIDRawLinearCapture", 1
        )[1].split("void USpSceneCaptureComponent2D::PrepareCLIDCapture", 1)[0]
        configuration = source.split(
            "bool USpSceneCaptureComponent2D::GetRuntimeCLIDRawConfigurationValid", 1
        )[1].split("bool USpSceneCaptureComponent2D::GetRuntimeReadPixelData", 1)[0]
        getter = source.split(
            "bool USpSceneCaptureComponent2D::GetRuntimePreExposureDisabled", 1
        )[1].split("bool USpSceneCaptureComponent2D::GetRuntimeManualExposureConfigured", 1)[0]

        self.assertIn('"EyeAdaptation"', source)
        self.assertIn("SetShowFlagSettings(getCLIDRawShowFlagSettings())", configure)
        self.assertIn("GetRuntimePreExposureDisabled()", configuration)
        self.assertIn("return !ShowFlags.EyeAdaptation;", getter)
        self.assertNotIn("IConsoleManager", getter)
        self.assertNotIn("FindConsoleVariable", getter)

    def test_flashlight_workflows_do_not_request_removed_pre_exposure_cvar(self):
        for relative_path in (
                "examples/flashlight/run.py",
                "examples/flashlight/run_orbit_collection.py"):
            text = (ROOT / relative_path).read_text(encoding="utf-8")
            self.assertNotIn("r.UsePreExposure", text)

    def test_exposure_join_failure_zeros_pixels_and_clears_all_completed_evidence(self):
        source = COMPONENT_SOURCE.read_text(encoding="utf-8")
        join = source.split(
            "USpSceneCaptureComponent2D::FSpCaptureMetadata\n"
            "USpSceneCaptureComponent2D::joinRendererPreExposure_RenderThread", 1
        )[1].split("void USpSceneCaptureComponent2D::publishCompletedCaptureMetadata", 1)[0]
        self.assertIn("return FSpCaptureMetadata();", join)
        self.assertNotIn(
            "FSpCaptureMetadata joined_capture_metadata = capture_metadata;", join.split("if (", 1)[0])

        consumer = source.split(
            "ENQUEUE_RENDER_COMMAND(SpReadCLIDSubmissionSnapshot)", 1
        )[1].split("} else {", 1)[0]
        failure = consumer.split("if (", 1)[1].split(
            "copyPixelsFromStagingToCPU_RenderThread", 1)[0]
        self.assertIn("clearPixelDestination(dest_ptr)", failure)
        self.assertIn("invalidateCompletedCaptureMetadata()", failure)
        self.assertIn("armed_view_submission_identity_.store", failure)
        self.assertIn("clid_capture_submission_pending_.store", failure)

        invalidation = source.split(
            "void USpSceneCaptureComponent2D::invalidateCompletedCaptureMetadata", 1
        )[1].split("void USpSceneCaptureComponent2D::clearPixelDestination", 1)[0]
        for field in (
                "runtime_readback_row_pitch_bytes_", "runtime_readback_buffer_height_",
                "completed_capture_serial_", "completed_capture_transaction_identity_",
                "completed_engine_frame_identity_", "completed_camera_cut_applied_",
                "completed_capture_pre_exposure_", "completed_capture_exposure_scale_"):
            self.assertIn(field + ".store", invalidation)

    def test_mapped_height_is_requested_and_insufficient_height_fails_closed(self):
        header = COMPONENT_HEADER.read_text(encoding="utf-8")
        source = COMPONENT_SOURCE.read_text(encoding="utf-8")
        copy = source.split(
            "void USpSceneCaptureComponent2D::copyPixelsFromStagingToCPU_RenderThread", 1
        )[1].split(
            "USpSceneCaptureComponent2D::snapshotSubmittedCaptureMetadata", 1)[0]
        self.assertIn("row_pitch_in_pixels, &buffer_height", copy)
        self.assertIn("buffer_height >= Height", copy)
        invalid = copy.split(
            "if (clid_raw_linear_capture_configured_ && !mapped_extent_valid)", 1
        )[1].split("SP_ASSERT(src_ptr)", 1)[0]
        self.assertIn("readback->Unlock()", invalid)
        self.assertIn("clearPixelDestination(dest_ptr)", invalid)
        self.assertIn("invalidateCompletedCaptureMetadata()", invalid)
        self.assertIn("GetRuntimeReadbackBufferHeight();", header)

    def test_capture_is_armed_and_exact_output_is_snapshotted_before_readback(self):
        source = COMPONENT_SOURCE.read_text(encoding="utf-8")
        prepare = source.split(
            "void USpSceneCaptureComponent2D::PrepareCLIDCapture", 1)[1].split(
                "float USpSceneCaptureComponent2D::GetRuntimeFOVAngle", 1)[0]
        self.assertIn("renderer_pre_exposure_latch_.arm_GameThread", prepare)
        self.assertNotIn("CapturePreExposure = 1.0f", prepare)

        snapshot = source.split(
            "void USpSceneCaptureComponent2D::enqueueCLIDSubmissionSnapshot_RenderThread",
            1)[1].split("// callbacks", 1)[0]
        self.assertIn("if (!clid_raw_linear_capture_configured_)", snapshot)
        self.assertLess(
            snapshot.index("if (!clid_raw_linear_capture_configured_)"),
            snapshot.index("renderer_pre_exposure_latch_.invalidate_RenderThread()"))
        join = snapshot.index("joinRendererPreExposure_RenderThread")
        enqueue = snapshot.index("AddEnqueueCopyPass")
        self.assertLess(join, enqueue)
        self.assertIn("ViewSubmissionIdentity != view_submission_identity", snapshot)
        self.assertIn("compare_exchange_strong", snapshot)

        single = source.split(
            "SpPackedArray USpSceneCaptureComponent2D::readPixelsSingleBuffered", 1)[1].split(
                "// double-buffered mode", 1)[0]
        clid_consumer = single.split(
            "if (clid_raw_linear_capture_configured_)", 1)[1].split(
                "} else {", 1)[0]
        self.assertIn("ECLIDSnapshotState::Enqueued", clid_consumer)
        self.assertIn("readback_capture_metadata_", clid_consumer)
        self.assertNotIn("GameThread_GetRenderTargetResource", clid_consumer)
        self.assertNotIn(
            "enqueueCopyPixelsFromGPUToStagingAndImmediateFlush_RenderThread",
            clid_consumer)

        patch = PATCH.read_text(encoding="utf-8")
        scene_capture = patch.split(
            "diff --git a/Engine/Source/Runtime/Renderer/Private/SceneCaptureRendering.cpp",
            1)[1].split(
                "diff --git a/Engine/Source/Runtime/Renderer/Private/SceneVisibility.cpp",
                1)[0]
        self.assertEqual(scene_capture.count(
            "PostSceneCapture_RenderThread(GraphBuilder, ExactView, OutputTexture)"), 2)
        for hook in scene_capture.split(
                "PostSceneCapture_RenderThread(GraphBuilder, ExactView, OutputTexture)")[:-1]:
            region = hook.rsplit("@@", 1)[-1]
            self.assertLess(
                region.index("FGenerateMips::Execute"),
                region.index("GetSceneCaptureViewSubmissionIdentity"))

    def test_shared_target_overwrite_and_snapshot_fail_closed_adversaries(self):
        class ExactSnapshotBinder:
            def __init__(self):
                self.state = "empty"
                self.serial = -1
                self.token = 0
                self.pixels = None

            def arm(self, serial, token):
                if self.state not in ("empty", "consumed") or serial < 0 or token == 0:
                    self.state = "ambiguous"
                    return False
                self.state = "empty"
                self.serial = serial
                self.token = token
                self.pixels = None
                return True

            def snapshot(self, serial, token, shared_target):
                if (self.state != "empty" or serial != self.serial or
                        token != self.token):
                    self.state = "ambiguous"
                    self.pixels = None
                    return False
                self.pixels = bytes(shared_target)
                self.state = "enqueued"
                return True

            def invalidate(self):
                self.state = "ambiguous"
                self.pixels = None

            def consume(self, serial, token):
                if (self.state != "enqueued" or serial != self.serial or
                        token != self.token or self.pixels is None):
                    self.state = "ambiguous"
                    return None
                self.state = "consumed"
                return self.pixels

        # A and B render through the same target. B overwrites it before A is
        # consumed, but A can only return the immutable copy made in A's graph.
        shared_target = bytearray(b"AAAA")
        capture_a = ExactSnapshotBinder()
        capture_b = ExactSnapshotBinder()
        self.assertTrue(capture_a.arm(1, 1001))
        self.assertTrue(capture_b.arm(1, 2001))
        self.assertTrue(capture_a.snapshot(1, 1001, shared_target))
        shared_target[:] = b"BBBB"
        self.assertTrue(capture_b.snapshot(1, 2001, shared_target))
        self.assertEqual(capture_a.consume(1, 1001), b"AAAA")
        self.assertEqual(capture_b.consume(1, 2001), b"BBBB")

        missing = ExactSnapshotBinder()
        self.assertTrue(missing.arm(2, 1002))
        self.assertIsNone(missing.consume(2, 1002))

        duplicate = ExactSnapshotBinder()
        self.assertTrue(duplicate.arm(3, 1003))
        self.assertTrue(duplicate.snapshot(3, 1003, b"CCCC"))
        self.assertFalse(duplicate.snapshot(3, 1003, b"DDDD"))
        self.assertIsNone(duplicate.consume(3, 1003))

        mismatch = ExactSnapshotBinder()
        self.assertTrue(mismatch.arm(4, 1004))
        self.assertFalse(mismatch.snapshot(5, 1004, b"EEEE"))
        self.assertIsNone(mismatch.consume(4, 1004))

        invalidated = ExactSnapshotBinder()
        self.assertTrue(invalidated.arm(5, 1005))
        self.assertTrue(invalidated.snapshot(5, 1005, b"FFFF"))
        invalidated.invalidate()
        self.assertIsNone(invalidated.consume(5, 1005))

        reused = ExactSnapshotBinder()
        self.assertTrue(reused.arm(6, 1006))
        self.assertTrue(reused.snapshot(6, 1006, b"GGGG"))
        self.assertEqual(reused.consume(6, 1006), b"GGGG")
        self.assertTrue(reused.arm(7, 1007))
        self.assertIsNone(reused.consume(6, 1006))

    def test_atomic_latch_rejects_ambiguity_mismatch_reuse_and_invalid_observations(self):
        compiler = os.environ.get("CXX", "c++")
        harness = textwrap.dedent(
            r'''
            #include <atomic>
            #include <cmath>
            #include <thread>
            #include "SpRendererPreExposureLatch.h"

            int main()
            {
                FSpRendererPreExposureLatch latch;
                if (!latch.arm_GameThread(7, 1001)) return 1;
                if (latch.join_RenderThread(7, 1001).CaptureSerial != -1) return 2;

                latch.observe_RenderThread(1001, 101, true, 4.0f);
                if (latch.join_RenderThread(8, 1001).CaptureSerial != -1) return 3;
                if (latch.join_RenderThread(7, 9999).CaptureSerial != -1) return 4;
                auto valid = latch.join_RenderThread(7, 1001);
                if (valid.CaptureSerial != 7 || valid.RendererFrameIdentity != 101 ||
                        valid.ViewSubmissionIdentity != 1001 || !valid.CameraCutApplied ||
                        valid.PreExposure != 4.0f || valid.DerivedExposureScale != 0.25f) return 5;

                // Reusing either the serial or token is rejected and clears evidence.
                if (latch.arm_GameThread(7, 1002)) return 6;
                if (latch.arm_GameThread(8, 1001)) return 7;
                if (!latch.arm_GameThread(8, 1002)) return 8;
                if (latch.join_RenderThread(7, 1001).CaptureSerial != -1 ||
                        latch.join_RenderThread(8, 1002).CaptureSerial != -1) return 9;

                // A callback for a view carrying the wrong token poisons the arm.
                latch.observe_RenderThread(9999, 102, true, 2.0f);
                latch.observe_RenderThread(1002, 102, true, 2.0f);
                if (latch.join_RenderThread(8, 1002).CaptureSerial != -1) return 10;

                // Multiple callbacks carrying the same token are ambiguous.
                if (!latch.arm_GameThread(9, 1003)) return 11;
                latch.observe_RenderThread(1003, 103, true, 2.0f);
                latch.observe_RenderThread(1003, 103, true, 2.0f);
                if (latch.join_RenderThread(9, 1003).CaptureSerial != -1) return 12;

                if (!latch.arm_GameThread(10, 1004)) return 13;
                latch.observe_RenderThread(1004, 104, true, std::nanf(""));
                if (latch.join_RenderThread(10, 1004).CaptureSerial != -1) return 14;
                if (!latch.arm_GameThread(11, 1005)) return 15;
                latch.observe_RenderThread(1005, 105, true, INFINITY);
                if (latch.join_RenderThread(11, 1005).CaptureSerial != -1) return 16;

                if (!latch.arm_GameThread(12, 1006)) return 17;
                latch.observe_RenderThread(1006, 106, false, 2.0f);
                auto derived = latch.join_RenderThread(12, 1006);
                if (derived.CaptureSerial != 12 || derived.CameraCutApplied ||
                        derived.DerivedExposureScale != 0.5f) return 18;
                latch.invalidate_RenderThread();
                if (latch.join_RenderThread(12, 1006).CaptureSerial != -1) return 19;

                // Deterministic concurrent arm/invalidate/join stress: an old-token
                // callback may only poison a newer arm, never authenticate it.
                for (int64_t serial = 13; serial < 1013; ++serial) {
                    const uint64_t old_token = static_cast<uint64_t>(serial + 994);
                    const uint64_t new_token = old_token + 1;
                    if (!latch.arm_GameThread(serial, old_token)) return 20;
                    std::atomic<bool> start{false};
                    std::thread observer([&]() {
                        while (!start.load(std::memory_order_acquire)) {}
                        latch.observe_RenderThread(old_token, serial, true, 2.0f);
                    });
                    std::thread armer([&]() {
                        while (!start.load(std::memory_order_acquire)) {}
                        latch.arm_GameThread(serial + 1, new_token);
                    });
                    start.store(true, std::memory_order_release);
                    observer.join();
                    armer.join();
                    auto concurrent = latch.join_RenderThread(serial + 1, new_token);
                    if (concurrent.CaptureSerial != -1) return 21;
                    latch.invalidate_GameThread();
                    if (latch.join_RenderThread(serial + 1, new_token).CaptureSerial != -1) return 22;
                    serial++;
                }
                return 0;
            }
            ''')
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "latch_test.cpp"
            binary = Path(temporary) / "latch_test"
            source.write_text(harness, encoding="utf-8")
            subprocess.run(
                [compiler, "-std=c++17", "-pthread", "-I", str(PLUGIN_DIR),
                 str(source), "-o", str(binary)],
                check=True, capture_output=True, text=True)
            subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    unittest.main()
