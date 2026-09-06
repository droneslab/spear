//
// Copyright (c) 2026 The SPEAR Development Team. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
//

#pragma once

#include <atomic>
#include <cmath>
#include <cstdint>

// Cross-thread join between the patched renderer callback and the later pixel
// readback command. A record is published by storing its serial last; readers
// require the same serial before and after loading the other atomic fields.
class FSpRendererPreExposureLatch
{
public:
    struct FObservation
    {
        int64_t CaptureSerial = -1;
        uint64_t ViewSubmissionIdentity = 0;
        int64_t RendererFrameIdentity = -1;
        bool CameraCutApplied = false;
        float PreExposure = -1.0f;
        // Derived evidence, never a second renderer observation.
        float DerivedExposureScale = -1.0f;
    };

    bool arm_GameThread(int64_t capture_serial, uint64_t view_submission_identity)
    {
        invalidatePublishedRecord();
        callback_count_.store(0, std::memory_order_relaxed);
        ambiguous_.store(false, std::memory_order_relaxed);
        const int64_t previous_serial = last_armed_capture_serial_.load(
            std::memory_order_acquire);
        const uint64_t previous_identity = last_armed_view_submission_identity_.load(
            std::memory_order_acquire);
        if (capture_serial < 0 || capture_serial <= previous_serial ||
                view_submission_identity == 0 ||
                view_submission_identity == previous_identity) {
            armed_capture_serial_.store(-1, std::memory_order_release);
            armed_view_submission_identity_.store(0, std::memory_order_release);
            return false;
        }
        last_armed_capture_serial_.store(capture_serial, std::memory_order_release);
        last_armed_view_submission_identity_.store(
            view_submission_identity, std::memory_order_release);
        armed_view_submission_identity_.store(
            view_submission_identity, std::memory_order_release);
        armed_capture_serial_.store(capture_serial, std::memory_order_release);
        return true;
    }

    void invalidate_GameThread()
    {
        armed_capture_serial_.store(-1, std::memory_order_release);
        armed_view_submission_identity_.store(0, std::memory_order_release);
        ambiguous_.store(true, std::memory_order_release);
        invalidatePublishedRecord();
    }

    void invalidate_RenderThread()
    {
        armed_capture_serial_.store(-1, std::memory_order_release);
        armed_view_submission_identity_.store(0, std::memory_order_release);
        ambiguous_.store(true, std::memory_order_release);
        invalidatePublishedRecord();
    }

    void observe_RenderThread(
        uint64_t view_submission_identity, int64_t renderer_frame_identity,
        bool camera_cut_applied, float pre_exposure)
    {
        const int64_t capture_serial =
            armed_capture_serial_.load(std::memory_order_acquire);
        const uint64_t armed_view_submission_identity =
            armed_view_submission_identity_.load(std::memory_order_acquire);
        // Invalid observations actively clear publication so a stale valid
        // scalar can never be joined to the currently armed capture.
        published_capture_serial_.store(-1, std::memory_order_release);
        const uint32_t prior_callback_count = callback_count_.fetch_add(
            1, std::memory_order_acq_rel);
        if (prior_callback_count != 0) {
            ambiguous_.store(true, std::memory_order_release);
        }
        if (capture_serial < 0 || view_submission_identity == 0 ||
                view_submission_identity != armed_view_submission_identity ||
                prior_callback_count != 0 || renderer_frame_identity < 0 ||
                !std::isfinite(pre_exposure) || pre_exposure <= 0.0f) {
            if (view_submission_identity != armed_view_submission_identity ||
                    prior_callback_count != 0) {
                ambiguous_.store(true, std::memory_order_release);
            }
            published_view_submission_identity_.store(0, std::memory_order_relaxed);
            published_renderer_frame_identity_.store(-1, std::memory_order_relaxed);
            published_camera_cut_applied_.store(false, std::memory_order_relaxed);
            published_pre_exposure_.store(-1.0f, std::memory_order_relaxed);
            return;
        }
        published_view_submission_identity_.store(
            view_submission_identity, std::memory_order_relaxed);
        published_renderer_frame_identity_.store(
            renderer_frame_identity, std::memory_order_relaxed);
        published_camera_cut_applied_.store(
            camera_cut_applied, std::memory_order_relaxed);
        published_pre_exposure_.store(pre_exposure, std::memory_order_relaxed);
        published_capture_serial_.store(capture_serial, std::memory_order_release);
    }

    FObservation join_RenderThread(
        int64_t expected_capture_serial,
        uint64_t expected_view_submission_identity) const
    {
        FObservation observation;
        if (expected_capture_serial < 0 || expected_view_submission_identity == 0 ||
                ambiguous_.load(std::memory_order_acquire) ||
                armed_capture_serial_.load(std::memory_order_acquire) !=
                    expected_capture_serial ||
                armed_view_submission_identity_.load(std::memory_order_acquire) !=
                    expected_view_submission_identity ||
                published_capture_serial_.load(std::memory_order_acquire) !=
                    expected_capture_serial) {
            return observation;
        }

        const uint64_t view_submission_identity =
            published_view_submission_identity_.load(std::memory_order_relaxed);
        const int64_t renderer_frame_identity =
            published_renderer_frame_identity_.load(std::memory_order_relaxed);
        const bool camera_cut_applied =
            published_camera_cut_applied_.load(std::memory_order_relaxed);
        const float pre_exposure =
            published_pre_exposure_.load(std::memory_order_relaxed);
        if (ambiguous_.load(std::memory_order_acquire) ||
                published_capture_serial_.load(std::memory_order_acquire) !=
                expected_capture_serial || renderer_frame_identity < 0 ||
                view_submission_identity != expected_view_submission_identity ||
                !std::isfinite(pre_exposure) || pre_exposure <= 0.0f) {
            return observation;
        }

        const float derived_exposure_scale = 1.0f / pre_exposure;
        if (!std::isfinite(derived_exposure_scale) ||
                derived_exposure_scale <= 0.0f) {
            return observation;
        }
        observation.CaptureSerial = expected_capture_serial;
        observation.ViewSubmissionIdentity = view_submission_identity;
        observation.RendererFrameIdentity = renderer_frame_identity;
        observation.CameraCutApplied = camera_cut_applied;
        observation.PreExposure = pre_exposure;
        observation.DerivedExposureScale = derived_exposure_scale;
        return observation;
    }

private:
    void invalidatePublishedRecord()
    {
        published_capture_serial_.store(-1, std::memory_order_release);
        published_view_submission_identity_.store(0, std::memory_order_relaxed);
        published_renderer_frame_identity_.store(-1, std::memory_order_relaxed);
        published_camera_cut_applied_.store(false, std::memory_order_relaxed);
        published_pre_exposure_.store(-1.0f, std::memory_order_relaxed);
    }

    std::atomic<int64_t> armed_capture_serial_ = -1;
    std::atomic<uint64_t> armed_view_submission_identity_ = 0;
    std::atomic<int64_t> last_armed_capture_serial_ = -1;
    std::atomic<uint64_t> last_armed_view_submission_identity_ = 0;
    std::atomic<uint32_t> callback_count_ = 0;
    std::atomic<bool> ambiguous_ = false;
    std::atomic<int64_t> published_capture_serial_ = -1;
    std::atomic<uint64_t> published_view_submission_identity_ = 0;
    std::atomic<int64_t> published_renderer_frame_identity_ = -1;
    std::atomic<bool> published_camera_cut_applied_ = false;
    std::atomic<float> published_pre_exposure_ = -1.0f;
};
