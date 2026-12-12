//
// Copyright (c) 2025 The SPEAR Development Team. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
// Copyright (c) 2022 Intel. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
//

#pragma once

#include <array>
#include <atomic>
#include <chrono>
#include <memory> // std::unique_ptr
#include <vector>

#include <Components/SceneCaptureComponent2D.h>
#include <Containers/Array.h>
#include <Containers/EnumAsByte.h>
#include <Delegates/IDelegateInstance.h>      // FDelegateHandle
#include <Engine/EngineTypes.h>               // EEndPlayReason
#include <Engine/TextureRenderTarget2D.h>     // ETextureRenderTargetFormat
#include <HAL/Platform.h>                     // int32, uint32
#include <RHIFwd.h>                           // FGPUFenceRHIRef
#include <RHIGPUReadback.h>                   // FRHIGPUTextureReadback
#include <Runtime/Launch/Resources/Version.h> // ENGINE_*_VERSION
#include <SceneView.h>                        // FSceneViewFamily
#include <SceneViewExtension.h>               // FAutoRegister, FSceneViewExtensionBase, FSceneViewExtensions
#include <Templates/SharedPointer.h>          // TSharedPtr
#include <Templates/SharedPointerFwd.h>       // ESPMode
#include <TextureResource.h>                  // FTextureRenderTargetResource
#include <UObject/ObjectMacros.h>             // GENERATED_BODY, UCLASS, UFUNCTION, UPROPERTY

#include "SpCore/Assert.h"
#include "SpCore/Boost.h"
#include "SpCore/SharedMemory.h"
#include "SpCore/SpArray.h"
#include "SpCore/SpFuncComponent.h"
#include "SpCore/Std.h"

#include "SpUnrealTypes/SpMeshProxyComponentManager.h"
#include "SpUnrealTypes/SpRendererPreExposureLatch.h"

#include "SpSceneCaptureComponent2D.generated.h"

#if ENGINE_MAJOR_VERSION != 5 || ENGINE_MINOR_VERSION != 5 || ENGINE_PATCH_VERSION != 4
#error "SPEAR renderer-current pre-exposure evidence is pinned to Unreal Engine 5.5.4."
#endif

#ifndef SPEAR_UE55_RENDERER_CURRENT_PRE_EXPOSURE_HOOK
#error "Apply editor/ue5.5.4-patches/0001-spear-renderer-current-pre-exposure-hook.patch before building SPEAR."
#endif

class FRDGBuilder;
class FRDGTexture;
class FRHICommandListImmediate;
class FRenderTarget;
class UMaterial;
class UMaterialInstanceDynamic;

class FSpSceneViewExtensionBase : public FSceneViewExtensionBase
{
public:
    FSpSceneViewExtensionBase(const FAutoRegister& auto_register, USpSceneCaptureComponent2D* component);

    // Game-thread lifecycle controls. Deactivation is published before the
    // owner drains render work, so no later callback may dereference it.
    void refreshCaptureRenderTarget_GameThread();
    void armViewSubmissionIdentity_GameThread(uint64 view_submission_identity);
    void deactivate_GameThread();

    void SetupViewFamily(FSceneViewFamily& in_view_family) override;
    void SetupView(FSceneViewFamily& in_view_family, FSceneView& in_view) override;
    void BeginRenderViewFamily(FSceneViewFamily& in_view_family) override;
    void PostUpdatePreExposure_RenderThread(
        FRDGBuilder& graph_builder, const FSceneView& in_view,
        float renderer_current_pre_exposure) override;
    void PostRenderViewFamily_RenderThread(FRDGBuilder& graph_builder, FSceneViewFamily& in_view_family) override;
    void PostSceneCapture_RenderThread(
        FRDGBuilder& graph_builder, const FSceneView& in_view,
        FRDGTexture* exact_output_texture) override;

protected:
    virtual void setupViewFamily(FSceneViewFamily& view_family) {};
    virtual void setupView(FSceneViewFamily& view_family, FSceneView& view) {};
    virtual void beginRenderViewFamily(FSceneViewFamily& view_family) {};
    virtual void postUpdatePreExposure_RenderThread(
        const FSceneView& view, float renderer_current_pre_exposure) {};
    virtual void postRenderViewFamily_RenderThread(FSceneViewFamily& view_family) {};
    virtual void postSceneCapture_RenderThread(
        FRDGBuilder& graph_builder, const FSceneView& view,
        FRDGTexture* exact_output_texture) {};

    USpSceneCaptureComponent2D* getComponent() { SP_ASSERT(component_); return component_; };

private:
    bool shouldHandleViewFamily(const FSceneViewFamily* view_family) const;
    bool shouldHandleView(const FSceneViewFamily* view_family, const FSceneView* view) const;

    // component_ is only dereferenced while active_ is true. The component
    // stores false and FlushRenderingCommands() before releasing any state;
    // the extension can outlive the UObject, but an inactive callback cannot
    // observe or dereference the raw owner pointer.
    USpSceneCaptureComponent2D* component_ = nullptr;
    std::atomic<const FRenderTarget*> capture_render_target_ = nullptr;
    std::atomic<uint64> armed_view_submission_identity_ = 0;
    std::atomic<bool> active_ = false;
};

class FSpSceneViewExtension : public FSpSceneViewExtensionBase
{
public:
    FSpSceneViewExtension(const FAutoRegister& auto_register, USpSceneCaptureComponent2D* component);
protected:
    void setupView(FSceneViewFamily& view_family, FSceneView& view) override;
    void postUpdatePreExposure_RenderThread(
        const FSceneView& view, float renderer_current_pre_exposure) override;
    void postRenderViewFamily_RenderThread(FSceneViewFamily& view_family) override;
    void postSceneCapture_RenderThread(
        FRDGBuilder& graph_builder, const FSceneView& view,
        FRDGTexture* exact_output_texture) override;
};

UENUM()
enum class ESpBufferingMode : uint8
{
    SingleBuffered = 0,
    DoubleBuffered = 1,
    TripleBuffered = 2
};

// We need meta=(BlueprintSpawnableComponent) for the component to show up when using the "+Add" button in the editor.
UCLASS(ClassGroup="SPEAR", HideCategories=(Activation, AssetUserData, Collision, Cooking, LOD, Navigation, Physics, Rendering, Tags), meta=(BlueprintSpawnableComponent))
class USpSceneCaptureComponent2D : public USceneCaptureComponent2D
{
    GENERATED_BODY()
public:
    USpSceneCaptureComponent2D();
    ~USpSceneCaptureComponent2D() = default;

    // UActorComponent interface
    void BeginPlay() override;
    void EndPlay(const EEndPlayReason::Type end_play_reason) override;
    void BeginDestroy() override;

    UFUNCTION(BlueprintCallable, CallInEditor, Category="SPEAR")
    void Initialize();
    UFUNCTION(BlueprintCallable, CallInEditor, Category="SPEAR")
    void Terminate();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool IsInitialized();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    void ConfigureCLIDIsolation();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    void ConfigureCLIDRawLinearCapture();
    // Separate scene-linear mode: persistent Lumen lighting, never strict CLID.
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    void ConfigureLumenRawLinearCapture();
    // Calibrated pinhole intrinsics for an overscanned scene-linear capture.
    // Lens distortion is applied later to linear RGB, before Bayer sampling.
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    void ConfigureCalibratedOffAxisProjection(float FxPixels, float FyPixels,
        float CxPixels, float CyPixels, int32 ImageWidth, int32 ImageHeight,
        float NearPlaneCm);
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeCalibratedOffAxisProjectionValid();
    // Renderer-observed values for the exact completed capture, not merely
    // the game-thread CustomProjectionMatrix property.
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    FString GetRuntimeEffectiveProjectionMatrixCsv();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    int32 GetRuntimeEffectiveProjectionWidth();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    int32 GetRuntimeEffectiveProjectionHeight();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    void SetCaptureWorldPaused(bool Paused);
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeCaptureWorldPaused();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    float GetRuntimeCaptureWorldTimeSeconds();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeLumenRawConfigurationValid();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeLumenRawViewObserved();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    void PrepareCLIDCapture(int64 CaptureTransactionIdentity);
    // SingleBuffered only. Render the same tagged output while retaining
    // completion evidence only; buffered frame-driven copies are unsupported.
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    void PrepareCLIDRenderOnlyCapture(int64 CaptureTransactionIdentity);
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool CompleteCLIDRenderOnlyCapture();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeCompletedCaptureHasPixels();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    float GetRuntimeFOVAngle();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    int32 GetRuntimeWidth();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    int32 GetRuntimeHeight();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeAlwaysPersistRenderingState();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeCameraCutThisFrame();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeDynamicGlobalIlluminationDisabled();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeReflectionDisabled();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeCLIDIsolationShowFlagsConfigured();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeCLIDRawConfigurationValid();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeReadPixelData();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    FString GetRuntimeCaptureSourceDeclaration();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    FString GetRuntimeRenderTargetFormatDeclaration();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    FString GetRuntimePixelFormatDeclaration();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    FString GetRuntimeChannelDataTypeDeclaration();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    int32 GetRuntimeNumChannelsPerPixel();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeRenderTargetSRGB();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeRenderTargetForceLinearGamma();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    float GetRuntimeRenderTargetGamma();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeOverrideTextureRenderTargetFormat();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeOverrideTextureRenderTargetSRGB();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeOverrideTextureRenderTargetForceLinearGamma();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeOverrideTextureRenderTargetGamma();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeUseSceneViewExtension();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeCaptureEveryFrame();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeCaptureOnMovement();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    float GetRuntimePostProcessBlendWeight();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    FString GetRuntimeBufferingModeDeclaration();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimePreExposureDisabled();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeManualExposureConfigured();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimePostProcessConfigurationIntentValid();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeTemporalStateDisabled();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    int32 GetRuntimeReadbackRowPitchBytes();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    int32 GetRuntimeReadbackBufferHeight();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    FString GetRuntimeReadbackOrientationDeclaration();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    int64 GetRuntimeEngineFrameIdentity();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    int64 GetRuntimeCaptureSerial();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    int64 GetRuntimeCaptureTransactionIdentity();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    bool GetRuntimeCameraCutAppliedToCompletedCapture();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    float GetRuntimeCapturePreExposure();
    UFUNCTION(BlueprintCallable, Category="SPEAR")
    float GetRuntimeCaptureExposureScale();

    // Patched-engine handoff read synchronously for the exact component
    // submission that constructs the scene renderer.
    uint64 GetSceneCaptureViewSubmissionIdentity() const override;
    void observeLumenRawView_RenderThread(const FSceneView& view);
    void observeEffectiveProjection_RenderThread(const FSceneView& view);

    // Called only by the patched scalar hook on the render thread.
    void latchRendererPreExposure_RenderThread(
        uint64 view_submission_identity, bool camera_cut_applied,
        float renderer_current_pre_exposure);

    // called from FSpSceneViewExtension::postRenderViewFamily_RenderThread to do post-render work on the render thread
    void postRender_RenderThread();

    // Called by the patched engine only after the exact tagged scene-capture
    // output has completed all mip-0 writes in its RDG graph. This queues a
    // submission-owned GPU staging snapshot before any later capture command
    // can overwrite a shared render target.
    void enqueueCLIDSubmissionSnapshot_RenderThread(
        FRDGBuilder& graph_builder, FRDGTexture* exact_output_texture,
        uint64 view_submission_identity);

    int32 getNumViewStates() { return ViewStates.Num(); }
    const FRenderTarget* getCaptureRenderTarget_GameThread() const;

    // BlueprintReadWrite is incompatible with uint32 so we use int32

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    int32 Width = 512;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    int32 Height = 512;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    int32 NumChannelsPerPixel = 4;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    ESpArrayDataType ChannelDataType = ESpArrayDataType::UInt8;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bOverrideTextureRenderTargetFormat = false;

    // TEnumAsByte avoids: "Error: You cannot use the raw enum name as a type for member variables, instead use TEnumAsByte or a C++11 enum class with an explicit underlying type."
    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    TEnumAsByte<ETextureRenderTargetFormat> TextureRenderTargetFormat = ETextureRenderTargetFormat::RTF_RGBA8_SRGB;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bOverrideTextureRenderTargetSRGB = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bTextureRenderTargetSRGB = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bOverrideTextureRenderTargetForceLinearGamma = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bTextureRenderTargetForceLinearGamma = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bOverrideTextureRenderTargetGamma = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    float TextureRenderTargetGamma = 0.0;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    UMaterial* Material = nullptr;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bUseSharedMemory = true;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bReadPixelData = true;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    ESpBufferingMode BufferingMode = ESpBufferingMode::SingleBuffered;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bPrintReadbackSpinWaitInfo = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    TSubclassOf<ASpMeshProxyComponentManager> MeshProxyComponentManagerClass;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bUseSceneViewExtension = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bPrintFrameTime = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bPrintFrameTimeEveryFrame = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category="SPEAR")
    bool bReadPixelsEveryFrame = false;

private:
    struct FSpCaptureMetadata
    {
        int64 CaptureSerial = -1;
        int64 CaptureTransactionIdentity = -1;
        uint64 ViewSubmissionIdentity = 0;
        int64 EngineFrameIdentity = -1;
        bool CameraCutApplied = false;
        float CapturePreExposure = -1.0f;
        float CaptureExposureScale = -1.0f;
    };

    // callbacks
    void beginFrameHandler();
    void endFrameHandler();

    // single-buffered mode
    SpPackedArray readPixelsSingleBuffered();

    // double-buffered mode
    void enqueueCopyPixelsDoubleBuffered();
    SpPackedArray readPixelsDoubleBuffered();

    // triple-buffered mode
    void enqueueCopyPixelsTripleBuffered();
    SpPackedArray readPixelsTripleBuffered();

    // game thread helpers
    SpPackedArray readPixelsImpl();
    SpPackedArray getPackedArray();

    // render thread helpers
    void enqueueCopyPixelsFromGPUToStagingAndImmediateFlush_RenderThread(FRHIGPUTextureReadback* readback, FRHICommandListImmediate& rhi_command_list_immediate, FTextureRenderTargetResource* render_target_resource);
    void copyPixelsFromStagingToCPU_RenderThread(
        FRHIGPUTextureReadback* readback, void* dest_ptr,
        const FSpCaptureMetadata& capture_metadata);
    FSpCaptureMetadata snapshotSubmittedCaptureMetadata() const;
    FSpCaptureMetadata joinRendererPreExposure_RenderThread(
        const FSpCaptureMetadata& capture_metadata);
    void publishCompletedCaptureMetadata(const FSpCaptureMetadata& capture_metadata, bool has_pixels = true);
    void invalidateCompletedCaptureMetadata();
    void clearPixelDestination(void* dest_ptr) const;

    // miscellaneous helpers
    void updateFrameTime();

    UPROPERTY(VisibleAnywhere, Category="SPEAR")
    bool bIsInitialized = false;

    UPROPERTY(VisibleAnywhere, Category="SPEAR")
    USpFuncComponent* SpFuncComponent = nullptr;

    bool is_initialized_ = false;
    bool calibrated_projection_configured_ = false;
    float calibrated_fx_pixels_ = 0.0f;
    float calibrated_fy_pixels_ = 0.0f;
    float calibrated_cx_pixels_ = 0.0f;
    float calibrated_cy_pixels_ = 0.0f;
    float calibrated_near_plane_cm_ = 0.0f;
    int32 calibrated_image_width_ = 0;
    int32 calibrated_image_height_ = 0;
    TSharedPtr<FSpSceneViewExtension, ESPMode::ThreadSafe> scene_view_extension_ = nullptr;
    UMaterialInstanceDynamic* material_instance_dynamic_ = nullptr;
    std::unique_ptr<SharedMemoryRegion> shared_memory_region_ = nullptr;
    SpArraySharedMemoryView shared_memory_view_;

    // Scratchpad buffer for staging-to-CPU pixel data (only allocated when !bUseSharedMemory).
    std::vector<uint8_t, SpAlignedAllocator<uint8_t, 4096>> scratchpad_;

    // State for buffered readback (SingleBuffered and DoubleBuffered use index 0 only, TripleBuffered alternates uses both in an alternating fashion).
    std::array<std::unique_ptr<FRHIGPUTextureReadback>, 2> readback_buffers_;
    std::array<FSpCaptureMetadata, 2> readback_capture_metadata_;
    int readback_enqueue_index_ = 0;             // GT-only: used by TripleBuffered to alternate buffers
    bool readback_primed_ = false;               // GT-only: one-way latch, true after first enqueueCopyPixelsTripleBuffered call
    std::atomic<int> num_readbacks_pending_ = 0; // GT increments in enqueueCopyPixelsDoubleBuffered/enqueueCopyPixelsTripleBuffered, RT decrements in postRender_RenderThread/enqueueCopyPixelsTripleBuffered

    // Additional state for measuring "standalone" and "standalone + extra work" frame rates.
    FDelegateHandle begin_frame_handle_;
    FDelegateHandle end_frame_handle_;
    SpPackedArray scratchpad_packed_array_;
    boost::circular_buffer<double> previous_time_deltas_;
    std::chrono::time_point<std::chrono::high_resolution_clock> previous_time_point_;
    int frame_index_ = 0;
    bool clid_raw_linear_capture_configured_ = false;
    bool lumen_raw_linear_capture_configured_ = false;
    bool isRawLinearFormatValid();
    std::atomic<bool> lumen_raw_view_observed_ = false;
    std::atomic<int32> runtime_readback_row_pitch_bytes_ = 0;
    std::atomic<int32> runtime_readback_buffer_height_ = 0;
    int64 next_capture_serial_ = 0; // game-thread only
    // PrepareCLIDCapture creates this identity record on the game thread. A
    // second Prepare is rejected until the corresponding pixels publish, so
    // identity can never be relabeled by an interleaved submission.
    FSpCaptureMetadata submitted_capture_metadata_;
    std::atomic<bool> clid_capture_submission_pending_ = false;
    // GT arms and completes serialized render-only transactions. RT reads mode
    // during exact-output submission, writes the fence, and publishes metadata.
    std::atomic<bool> clid_render_only_submission_ = false;
    FGPUFenceRHIRef render_only_fence_;
    std::atomic<bool> completed_capture_has_pixels_ = false;
    std::atomic<uint64> armed_view_submission_identity_ = 0;
    FSpRendererPreExposureLatch renderer_pre_exposure_latch_;
    std::atomic<int64> completed_capture_serial_ = -1;
    std::atomic<int64> completed_capture_transaction_identity_ = -1;
    std::atomic<int64> completed_engine_frame_identity_ = -1;
    std::atomic<bool> completed_camera_cut_applied_ = false;
    std::atomic<float> completed_capture_pre_exposure_ = -1.0f;
    std::atomic<float> completed_capture_exposure_scale_ = -1.0f;
    std::atomic<uint64> completed_view_submission_identity_ = 0;
    std::array<std::atomic<float>, 16> effective_projection_matrix_{};
    std::atomic<uint64> effective_projection_view_submission_identity_ = 0;
    std::atomic<int32> effective_projection_width_ = 0;
    std::atomic<int32> effective_projection_height_ = 0;
    enum class ECLIDSnapshotState : uint8
    {
        Empty = 0,
        Enqueued = 1,
        Ambiguous = 2,
        Consumed = 3
    };
    std::atomic<ECLIDSnapshotState> clid_snapshot_state_ = ECLIDSnapshotState::Empty;
};
