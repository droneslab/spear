//
// Copyright (c) 2025 The SPEAR Development Team. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
// Copyright (c) 2022 Intel. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
//

#include "SpUnrealTypes/SpSceneCaptureComponent2D.h"

#include <stdint.h> // uint64_t

#include <atomic>
#include <chrono>
#include <cstring> // std::memcpy
#include <memory>  // std::make_unique
#include <numeric> // std::accumulate
#include <utility> // std::move

#include <Components/SceneCaptureComponent2D.h>
#include <Containers/Array.h>
#include <CoreGlobals.h>                 // GFrameNumberRenderThread
#include <Delegates/IDelegateInstance.h> // FDelegateHandle
#include <DynamicRHI.h>                  // RHICreateGPUFence
#include <Engine/World.h>
#include <Kismet/GameplayStatics.h>
#include <Materials/Material.h>
#include <Materials/MaterialInstanceDynamic.h>
#include <Math/Color.h>                  // FLinearColor
#include <RenderGraphBuilder.h>          // FRDGBuilder
#include <RenderGraphDefinitions.h>      // ERDGPassFlags
#include <RenderGraphEvent.h>            // RDG_EVENT_NAME
#include <RenderGraphResources.h>        // FRDGTexture
#include <RenderGraphUtils.h>            // AddEnqueueCopyPass
#include <RenderingThread.h>             // ENQUEUE_RENDER_COMMAND, FlushRenderingCommands
#include <RHI.h>                         // GPixelFormats, PF_FloatRGBA
#include <RHIAccess.h>                   // ERHIAccess
#include <RHICommandList.h>              // EImmediateFlushType, FRHICommandListImmediate, FRHITexture, FRHITransitionInfo
#include <RHIFwd.h>                      // FGPUFenceRHIRef
#include <RHIGPUReadback.h>              // FRHIGPUTextureReadback
#include <RHIResources.h>                // FRHIGPUFence
#include <SceneView.h>                   // FSceneViewFamily
#include <SceneViewExtension.h>          // FAutoRegister, FSceneViewExtensionBase, FSceneViewExtensions
#include <ScreenPass.h>
#include <ScreenRendering.h>
#include <Serialization/JsonWriter.h>
#include <ShaderParameterUtils.h>
#include <ShaderParameterMacros.h>       // BEGIN_SHADER_PARAMETER_STRUCT, RDG_TEXTURE_ACCESS
#include <Templates/SharedPointer.h>     // TSharedPtr
#include <TextureResource.h>             // FTextureRenderTargetResource
#include <UObject/UObjectGlobals.h>      // NewObject

#include "SpCore/Assert.h"
#include "SpCore/Boost.h"
#include "SpCore/Log.h"
#include "SpCore/SharedMemory.h"
#include "SpCore/SpArray.h"
#include "SpCore/SpFuncComponent.h"
#include "SpCore/Std.h"
#include "SpCore/Unreal.h"
#include "SpCore/UnrealUtils.h"

#include "SpUnrealTypes/SpMeshProxyComponentManager.h"

namespace
{
std::atomic<uint64> GNextSpViewSubmissionIdentity = 1;

BEGIN_SHADER_PARAMETER_STRUCT(FSpRenderOnlyCompletionParameters, )
    RDG_TEXTURE_ACCESS(Output, ERHIAccess::CopySrc)
END_SHADER_PARAMETER_STRUCT()

BEGIN_SHADER_PARAMETER_STRUCT(FSpMeanPassParameters, )
    RDG_TEXTURE_ACCESS(Input, ERHIAccess::SRVGraphics)
    RENDER_TARGET_BINDING_SLOTS()
END_SHADER_PARAMETER_STRUCT()

// Render-thread only. Entries live for exactly one eight-submission block,
// or until component teardown if the caller cancels a partial block.
struct FSpMeanBlock
{
    TRefCountPtr<IPooledRenderTarget> target;
    std::shared_ptr<std::atomic<int32>> count;
};

TMap<USpSceneCaptureComponent2D*, FSpMeanBlock> GSpMeanBlocks;

FRDGTextureRef accumulateMean(FRDGBuilder& graph, FRDGTextureRef input, FSpMeanBlock& block, int32 index)
{
    const FIntPoint size = input->Desc.Extent;
    FRDGTextureRef sum = nullptr;
    if (index == 0) {
        sum = graph.CreateTexture(FRDGTextureDesc::Create2D(size, PF_A32B32G32R32F, FClearValueBinding(FLinearColor(0, 0, 0, 0.125f)),
            TexCreate_RenderTargetable | TexCreate_ShaderResource), TEXT("SpMeanFP32"));
        block.target = graph.ConvertToExternalTexture(sum);
    } else {
        sum = graph.RegisterExternalTexture(block.target);
        SP_ASSERT(sum->Desc.Extent == size);
    }

    // Point sampling at matching extents. Scale by the exact binary factor
    // 1/8 stored in the untouched destination alpha, and add in submission order in FP32. Only the final mean is FP16.
    auto* parameters = graph.AllocParameters<FSpMeanPassParameters>();
    parameters->Input = input;
    parameters->RenderTargets[0] = FRenderTargetBinding(sum, index ? ERenderTargetLoadAction::ELoad : ERenderTargetLoadAction::EClear);
    const auto* shaders = GetGlobalShaderMap(GMaxRHIFeatureLevel);
    TShaderMapRef<FScreenPassVS> vertex(shaders);
    TShaderMapRef<FScreenPS> pixel(shaders);
    const FScreenPassTextureViewport viewport(size);
    auto* blend = TStaticBlendState<CW_RGB, BO_Add, BF_DestAlpha, BF_One>::GetRHI();
    AddDrawScreenPass(graph, RDG_EVENT_NAME("SpMeanAccumulate"), FScreenPassViewInfo(), viewport, viewport,
        FScreenPassPipelineState(vertex, pixel, blend), parameters,
        [pixel, input](FRHICommandList& commands) {
            SetShaderParametersLegacyPS(commands, pixel, TStaticSamplerState<SF_Point>::GetRHI(), input->GetRHI());
        });
    if (index != 7) {
        return sum;
    }
    FRDGTextureRef mean = graph.CreateTexture(FRDGTextureDesc::Create2D(size, PF_FloatRGBA, FClearValueBinding::None,
        TexCreate_RenderTargetable | TexCreate_ShaderResource), TEXT("SpMeanFP16"));
    AddDrawTexturePass(graph, FScreenPassViewInfo(), sum, mean, FIntPoint::ZeroValue, FIntPoint::ZeroValue, size);
    return mean;
}

TArray<FEngineShowFlagsSetting> getCLIDIsolationShowFlagSettings()
{
    TArray<FEngineShowFlagsSetting> settings;
    const TArray<FString> disabled_names = {
        "AmbientOcclusion", "AmbientCubemap", "Atmosphere", "Cloud", "DistanceFieldAO",
        "Fog", "GlobalIllumination", "IndirectLightingCache", "LightShafts", "LocalExposure",
        "LumenGlobalIllumination", "LumenReflections", "Materials", "ReflectionEnvironment",
        "ScreenSpaceAO", "ScreenSpaceReflections", "Specular", "SkyLighting", "VolumetricFog",
        "VolumetricLightmap"};
    for (const FString& name : disabled_names) {
        FEngineShowFlagsSetting setting;
        setting.ShowFlagName = name;
        setting.Enabled = false;
        settings.Add(setting);
    }
    FEngineShowFlagsSetting lighting_only;
    lighting_only.ShowFlagName = "LightingOnlyOverride";
    lighting_only.Enabled = true;
    settings.Add(lighting_only);
    return settings;
}

TArray<FEngineShowFlagsSetting> getCLIDRawShowFlagSettings()
{
    TArray<FEngineShowFlagsSetting> settings;
    const TArray<FString> disabled_names = {
        "AntiAliasing", "Bloom", "CameraImperfections", "ColorGrading", "DepthOfField",
        "EyeAdaptation", "LensFlares", "LocalExposure", "MotionBlur", "PostProcessing",
        "TemporalAA", "ToneCurve", "Tonemapper", "Vignette"};
    for (const FString& name : disabled_names) {
        FEngineShowFlagsSetting setting;
        setting.ShowFlagName = name;
        setting.Enabled = false;
        settings.Add(setting);
    }
    return settings;
}

int32 getDeclaredBytesPerPixel(const USpSceneCaptureComponent2D& component)
{
    const SpArrayDataType data_type = Unreal::getEnumValueAs<SpArrayDataType, ESpArrayDataType>(
        component.ChannelDataType);
    return component.NumChannelsPerPixel * SpArrayDataTypeUtils::getSizeOf(data_type);
}
}

FSpSceneViewExtensionBase::FSpSceneViewExtensionBase(const FAutoRegister& auto_register, USpSceneCaptureComponent2D* component) : FSceneViewExtensionBase(auto_register)
{
    SP_ASSERT(component);
    component_ = component;
    capture_render_target_.store(
        component_->getCaptureRenderTarget_GameThread(), std::memory_order_release);
    active_.store(true, std::memory_order_release);
}

void FSpSceneViewExtensionBase::refreshCaptureRenderTarget_GameThread()
{
    if (!active_.load(std::memory_order_acquire)) {
        return;
    }
    const FRenderTarget* current_target = component_->getCaptureRenderTarget_GameThread();
    const FRenderTarget* previous_target = capture_render_target_.load(std::memory_order_acquire);
    if (current_target == previous_target) {
        return;
    }

    // A target resource can be recreated without reinitializing the component.
    // Stop new callbacks and drain every callback carrying the old identity
    // before publishing the replacement. The owner and readback state remain
    // alive throughout this game-thread synchronization point.
    active_.store(false, std::memory_order_release);
    FlushRenderingCommands();
    capture_render_target_.store(current_target, std::memory_order_release);
    // A temporarily released resource publishes a null identity but keeps the
    // owner refreshable; only deactivate_GameThread is terminal.
    active_.store(true, std::memory_order_release);
}

void FSpSceneViewExtensionBase::deactivate_GameThread()
{
    active_.store(false, std::memory_order_release);
    armed_view_submission_identity_.store(0, std::memory_order_release);
}

void FSpSceneViewExtensionBase::armViewSubmissionIdentity_GameThread(
    uint64 view_submission_identity)
{
    SP_ASSERT(view_submission_identity != 0);
    armed_view_submission_identity_.store(
        view_submission_identity, std::memory_order_release);
}

void FSpSceneViewExtensionBase::SetupViewFamily(FSceneViewFamily& in_view_family)
{
    refreshCaptureRenderTarget_GameThread();
    if (shouldHandleViewFamily(&in_view_family)) {
        setupViewFamily(in_view_family);
    }
}

void FSpSceneViewExtensionBase::SetupView(FSceneViewFamily& in_view_family, FSceneView& in_view)
{
    refreshCaptureRenderTarget_GameThread();
    if (shouldHandleView(&in_view_family, &in_view)) {
        setupView(in_view_family, in_view);
    }
}

void FSpSceneViewExtensionBase::BeginRenderViewFamily(FSceneViewFamily& in_view_family)
{
    refreshCaptureRenderTarget_GameThread();
    if (shouldHandleViewFamily(&in_view_family)) {
        beginRenderViewFamily(in_view_family);
    }
}

void FSpSceneViewExtensionBase::PostUpdatePreExposure_RenderThread(
    FRDGBuilder& /*graph_builder*/, const FSceneView& in_view,
    float renderer_current_pre_exposure)
{
    const uint64 expected_identity = armed_view_submission_identity_.load(
        std::memory_order_acquire);
    if (active_.load(std::memory_order_acquire) && expected_identity != 0 &&
            in_view.GetSceneCaptureViewSubmissionIdentity() == expected_identity) {
        postUpdatePreExposure_RenderThread(in_view, renderer_current_pre_exposure);
    }
}

void FSpSceneViewExtensionBase::PostRenderViewFamily_RenderThread(FRDGBuilder& graph_builder, FSceneViewFamily& in_view_family)
{
    if (shouldHandleViewFamily(&in_view_family)) {
        postRenderViewFamily_RenderThread(in_view_family);
    }
}

void FSpSceneViewExtensionBase::PostSceneCapture_RenderThread(
    FRDGBuilder& graph_builder, const FSceneView& in_view,
    FRDGTexture* exact_output_texture)
{
    const uint64 expected_identity = armed_view_submission_identity_.load(
        std::memory_order_acquire);
    if (active_.load(std::memory_order_acquire) && expected_identity != 0 &&
            in_view.GetSceneCaptureViewSubmissionIdentity() == expected_identity) {
        postSceneCapture_RenderThread(
            graph_builder, in_view, exact_output_texture);
    }
}

bool FSpSceneViewExtensionBase::shouldHandleViewFamily(const FSceneViewFamily* view_family) const
{
    SP_ASSERT(view_family);
    for (int i = 0; i < view_family->Views.Num(); i++) {
        const FSceneView* view = view_family->Views[i];
        if (shouldHandleView(view_family, view)) {
            return true;
        }
    }
    return false;
}

bool FSpSceneViewExtensionBase::shouldHandleView(const FSceneViewFamily* view_family, const FSceneView* view) const
{
    SP_ASSERT(view_family);
    SP_ASSERT(view);

    if (!active_.load(std::memory_order_acquire)) {
        return false;
    }

    // UE 5.5 scene captures intentionally have a null State when rendering
    // history is disabled. The view-family render target is the identity that
    // USceneCaptureComponent2D passes into the exact submitted capture and is
    // valid regardless of view-state persistence.
    const FRenderTarget* capture_target = capture_render_target_.load(std::memory_order_acquire);
    return capture_target != nullptr && view_family->RenderTarget == capture_target;
}

FSpSceneViewExtension::FSpSceneViewExtension(const FAutoRegister& auto_register, USpSceneCaptureComponent2D* component) : FSpSceneViewExtensionBase(auto_register, component) {}

void FSpSceneViewExtension::setupView(FSceneViewFamily& view_family, FSceneView& view)
{
    // SetupView target matching is not exposure or camera-cut evidence. Those
    // values are sampled only from the engine-tagged exact view below.
    const TArray<FEngineShowFlagsSetting>& engine_show_flag_settings = getComponent()->GetShowFlagSettings();
    for (auto& engine_show_flag_setting : engine_show_flag_settings) {
        if (Unreal::toStdString(engine_show_flag_setting.ShowFlagName) == "LightingOnlyOverride" && engine_show_flag_setting.Enabled) {
            view.DiffuseOverrideParameter = FVector4f(GEngine->LightingOnlyBrightness.R, GEngine->LightingOnlyBrightness.G, GEngine->LightingOnlyBrightness.B, 0.0f);
            view.SpecularOverrideParameter = FVector4f(0.0f, 0.0f, 0.0f, 0.0f);
        }

        if (Unreal::toStdString(engine_show_flag_setting.ShowFlagName) == "Specular" && !engine_show_flag_setting.Enabled) {
            view.SpecularOverrideParameter = FVector4f(0.0f, 0.0f, 0.0f, 0.0f);
        }
    }
}

void FSpSceneViewExtension::postUpdatePreExposure_RenderThread(
    const FSceneView& view, float renderer_current_pre_exposure)
{
    // SetupView runs before the engine assigns the exact scene-capture
    // submission identity. This callback runs afterwards, so projection
    // evidence can be joined to the same submitted view as the pixel readback.
    getComponent()->observeEffectiveProjection_RenderThread(view);
    getComponent()->latchRendererPreExposure_RenderThread(
        view.GetSceneCaptureViewSubmissionIdentity(), view.bCameraCut,
        renderer_current_pre_exposure);
}

void FSpSceneViewExtension::postSceneCapture_RenderThread(
    FRDGBuilder& graph_builder, const FSceneView& view,
    FRDGTexture* exact_output_texture)
{
    getComponent()->observeLumenRawView_RenderThread(view);
    getComponent()->enqueueCLIDSubmissionSnapshot_RenderThread(
        graph_builder, exact_output_texture,
        view.GetSceneCaptureViewSubmissionIdentity());
}

void FSpSceneViewExtension::postRenderViewFamily_RenderThread(FSceneViewFamily& view_family)
{
    getComponent()->postRender_RenderThread();
}

USpSceneCaptureComponent2D::USpSceneCaptureComponent2D()
{
    SpFuncComponent = UnrealUtils::createSceneComponentInsideOwnerConstructor<USpFuncComponent>(this, "sp_func_component");
    SP_ASSERT(SpFuncComponent);

    // we want to be able to capture the scene even when the game is paused; note that we don't set
    // PrimaryActorTick.TickGroup because we don't want to interfere with when the base class component
    // gets ticked
    PrimaryComponentTick.bCanEverTick = true;
    PrimaryComponentTick.bTickEvenWhenPaused = true;

    SetVisibility(false); // disable rendering to texture
}

void USpSceneCaptureComponent2D::BeginPlay()
{
    USceneCaptureComponent2D::BeginPlay();
    bIsInitialized = false;
}

void USpSceneCaptureComponent2D::EndPlay(const EEndPlayReason::Type end_play_reason)
{
    Terminate();
    USceneCaptureComponent2D::EndPlay(end_play_reason);
}

void USpSceneCaptureComponent2D::BeginDestroy()
{
    Terminate();
    USceneCaptureComponent2D::BeginDestroy();
}

void USpSceneCaptureComponent2D::Initialize()
{
    if (IsInitialized()) {
        return;
    }

    TextureTarget = NewObject<UTextureRenderTarget2D>(this);
    SP_ASSERT(TextureTarget);
    TextureTarget->ClearColor = FLinearColor(1.0f, 1.0f, 0.0f, 1.0f); // bright yellow

    if (bOverrideTextureRenderTargetFormat) {
        TextureTarget->RenderTargetFormat = TextureRenderTargetFormat;
    }

    TextureTarget->InitAutoFormat(Width, Height);

    if (bOverrideTextureRenderTargetSRGB) {
        TextureTarget->SRGB = bTextureRenderTargetSRGB;
    }

    if (bOverrideTextureRenderTargetForceLinearGamma) {
        TextureTarget->bForceLinearGamma = bTextureRenderTargetForceLinearGamma;
    }

    if (bOverrideTextureRenderTargetGamma) {
        TextureTarget->TargetGamma = TextureRenderTargetGamma;
    }

    bool clear_render_target = true;
    TextureTarget->UpdateResourceImmediate(clear_render_target);
    SP_ASSERT(TextureTarget->GameThread_GetRenderTargetResource());

    const EPixelFormat actual_pixel_format = TextureTarget->GetFormat();
    const int32 actual_bytes_per_pixel = GPixelFormats[actual_pixel_format].BlockBytes;
    SP_ASSERT(actual_bytes_per_pixel == getDeclaredBytesPerPixel(*this));
    if (clid_raw_linear_capture_configured_) {
        SP_ASSERT(actual_pixel_format == PF_FloatRGBA);
        SP_ASSERT(GetRuntimeCLIDRawConfigurationValid() || GetRuntimeLumenRawConfigurationValid());
    }

    if (Material) {
        material_instance_dynamic_ = UMaterialInstanceDynamic::Create(Material, this);
        PostProcessSettings.AddBlendable(material_instance_dynamic_, 1.0f);
    }

    if (MeshProxyComponentManagerClass) {
        PrimitiveRenderMode = ESceneCapturePrimitiveRenderMode::PRM_UseShowOnlyList;
        for (auto manager : UnrealUtils::findActorsByClass<ASpMeshProxyComponentManager>(MeshProxyComponentManagerClass, GetWorld())) {
            ShowOnlyActors.Add(manager);
        }
    } else {
        for (auto manager : UnrealUtils::findActorsByType<ASpMeshProxyComponentManager>(GetWorld())) {
            HiddenActors.Add(manager);
        }
    }

    // ensure that the underlying view state data is stable across frames so FSpSceneViewExtensionBase can
    // match view state data to this component
    bAlwaysPersistRenderingState = !clid_raw_linear_capture_configured_ || lumen_raw_linear_capture_configured_;

    if (bUseSceneViewExtension || BufferingMode != ESpBufferingMode::SingleBuffered) {
        scene_view_extension_ = FSceneViewExtensions::NewExtension<FSpSceneViewExtension>(this);
    }

    // initialize state for measuring "standalone" and "standalone + extra work" frame rates

    if (bPrintFrameTimeEveryFrame || bReadPixelsEveryFrame) {
        begin_frame_handle_ = FCoreDelegates::OnBeginFrame.AddUObject(this, &USpSceneCaptureComponent2D::beginFrameHandler);
    }

    if (bReadPixelsEveryFrame) {
        end_frame_handle_ = FCoreDelegates::OnEndFrame.AddUObject(this, &USpSceneCaptureComponent2D::endFrameHandler);
    }

    if (bPrintFrameTimeEveryFrame) {
        int num_samples = 100;
        previous_time_deltas_.set_capacity(num_samples);
    }

    // allocate memory

    SpArrayDataType channel_data_type = Unreal::getEnumValueAs<SpArrayDataType, ESpArrayDataType>(ChannelDataType);
    uint64_t num_bytes = Height*Width*NumChannelsPerPixel*SpArrayDataTypeUtils::getSizeOf(channel_data_type);

    if (bUseSharedMemory) {
        SP_ASSERT(!shared_memory_region_);
        shared_memory_region_ = std::make_unique<SharedMemoryRegion>(num_bytes);
        SP_ASSERT(shared_memory_region_);
        shared_memory_view_ = SpArraySharedMemoryView(shared_memory_region_->getView(), "smem:sp_scene_capture_component_2d", SpArraySharedMemoryUsageFlags::ReturnValue);
        SpFuncComponent->registerSharedMemoryView(shared_memory_view_); // name needs to be unique per USpFuncComponent
    }

    if (!bUseSharedMemory) {
        scratchpad_.resize(num_bytes);
    }

    // allocate readback buffers
    if (BufferingMode == ESpBufferingMode::SingleBuffered) {
        readback_buffers_ = {std::make_unique<FRHIGPUTextureReadback>(Unreal::toFName("rhi_gpu_texture_readback_A")), nullptr};
    } else if (BufferingMode == ESpBufferingMode::DoubleBuffered) {
        readback_buffers_ = {std::make_unique<FRHIGPUTextureReadback>(Unreal::toFName("rhi_gpu_texture_readback_A")), nullptr};
        readback_enqueue_index_ = 0;
        readback_primed_ = false;
        num_readbacks_pending_ = 0;
    } else if (BufferingMode == ESpBufferingMode::TripleBuffered) {
        readback_buffers_ = {
            std::make_unique<FRHIGPUTextureReadback>(Unreal::toFName("rhi_gpu_texture_readback_A")),
            std::make_unique<FRHIGPUTextureReadback>(Unreal::toFName("rhi_gpu_texture_readback_B")) };
        readback_enqueue_index_ = 0;
        readback_primed_ = false;
        num_readbacks_pending_ = 0;
    }

    // register SpFuncs

    SpFuncComponent->registerFunc("enqueue_copy", [this](SpFuncDataBundle& args) -> SpFuncDataBundle {
        SP_ASSERT(!bReadPixelsEveryFrame);
        if (BufferingMode == ESpBufferingMode::DoubleBuffered) {
            enqueueCopyPixelsDoubleBuffered();
        } else if (BufferingMode == ESpBufferingMode::TripleBuffered) {
            enqueueCopyPixelsTripleBuffered();
        } else {
            SP_ASSERT(false);
        }
        return SpFuncDataBundle();
    });

    auto mean_count = std::make_shared<std::atomic<int32>>(0);
    SpFuncComponent->registerFunc("begin_clid_mean", [this, mean_count](SpFuncDataBundle&) {
        ENQUEUE_RENDER_COMMAND(SpBeginMean)([this, mean_count](FRHICommandListImmediate&) {
            SP_ASSERT(!GSpMeanBlocks.Contains(this));
            mean_count->store(0);
            GSpMeanBlocks.Add(this).count = mean_count;
        });
        return SpFuncDataBundle();
    });

    // Snapshot the same getters as the scalar path after the transaction completes.
    SpFuncComponent->registerFunc("clid_evidence", [this, mean_count](SpFuncDataBundle&) {
        FString json;
        auto writer = TJsonWriterFactory<>::Create(&json);
        writer->WriteObjectStart();
        writer->WriteValue(TEXT("mean_samples"), mean_count->load());
        writer->WriteValue(TEXT("GetRuntimeCLIDRawConfigurationValid"), GetRuntimeCLIDRawConfigurationValid());
        writer->WriteValue(TEXT("GetRuntimeReadPixelData"), GetRuntimeReadPixelData());
        writer->WriteValue(TEXT("GetRuntimeCaptureSourceDeclaration"), GetRuntimeCaptureSourceDeclaration());
        writer->WriteValue(TEXT("GetRuntimeRenderTargetFormatDeclaration"), GetRuntimeRenderTargetFormatDeclaration());
        writer->WriteValue(TEXT("GetRuntimePixelFormatDeclaration"), GetRuntimePixelFormatDeclaration());
        writer->WriteValue(TEXT("GetRuntimeChannelDataTypeDeclaration"), GetRuntimeChannelDataTypeDeclaration());
        writer->WriteValue(TEXT("GetRuntimeNumChannelsPerPixel"), GetRuntimeNumChannelsPerPixel());
        writer->WriteValue(TEXT("GetRuntimeWidth"), GetRuntimeWidth());
        writer->WriteValue(TEXT("GetRuntimeHeight"), GetRuntimeHeight());
        writer->WriteValue(TEXT("GetRuntimeFOVAngle"), GetRuntimeFOVAngle());
        writer->WriteValue(TEXT("GetRuntimeRenderTargetSRGB"), GetRuntimeRenderTargetSRGB());
        writer->WriteValue(TEXT("GetRuntimeRenderTargetForceLinearGamma"), GetRuntimeRenderTargetForceLinearGamma());
        writer->WriteValue(TEXT("GetRuntimeRenderTargetGamma"), GetRuntimeRenderTargetGamma());
        writer->WriteValue(TEXT("GetRuntimeOverrideTextureRenderTargetFormat"), GetRuntimeOverrideTextureRenderTargetFormat());
        writer->WriteValue(TEXT("GetRuntimeOverrideTextureRenderTargetSRGB"), GetRuntimeOverrideTextureRenderTargetSRGB());
        writer->WriteValue(TEXT("GetRuntimeOverrideTextureRenderTargetForceLinearGamma"), GetRuntimeOverrideTextureRenderTargetForceLinearGamma());
        writer->WriteValue(TEXT("GetRuntimeOverrideTextureRenderTargetGamma"), GetRuntimeOverrideTextureRenderTargetGamma());
        writer->WriteValue(TEXT("GetRuntimeUseSceneViewExtension"), GetRuntimeUseSceneViewExtension());
        writer->WriteValue(TEXT("GetRuntimeCaptureEveryFrame"), GetRuntimeCaptureEveryFrame());
        writer->WriteValue(TEXT("GetRuntimeCaptureOnMovement"), GetRuntimeCaptureOnMovement());
        writer->WriteValue(TEXT("GetRuntimeAlwaysPersistRenderingState"), GetRuntimeAlwaysPersistRenderingState());
        writer->WriteValue(TEXT("GetRuntimePostProcessBlendWeight"), GetRuntimePostProcessBlendWeight());
        writer->WriteValue(TEXT("GetRuntimeBufferingModeDeclaration"), GetRuntimeBufferingModeDeclaration());
        writer->WriteValue(TEXT("GetRuntimePreExposureDisabled"), GetRuntimePreExposureDisabled());
        writer->WriteValue(TEXT("GetRuntimeManualExposureConfigured"), GetRuntimeManualExposureConfigured());
        writer->WriteValue(TEXT("GetRuntimePostProcessConfigurationIntentValid"), GetRuntimePostProcessConfigurationIntentValid());
        writer->WriteValue(TEXT("GetRuntimeTemporalStateDisabled"), GetRuntimeTemporalStateDisabled());
        writer->WriteValue(TEXT("GetRuntimeReadbackRowPitchBytes"), GetRuntimeReadbackRowPitchBytes());
        writer->WriteValue(TEXT("GetRuntimeReadbackBufferHeight"), GetRuntimeReadbackBufferHeight());
        writer->WriteValue(TEXT("GetRuntimeReadbackOrientationDeclaration"), GetRuntimeReadbackOrientationDeclaration());
        writer->WriteValue(TEXT("GetRuntimeEngineFrameIdentity"), GetRuntimeEngineFrameIdentity());
        writer->WriteValue(TEXT("GetRuntimeCaptureSerial"), GetRuntimeCaptureSerial());
        writer->WriteValue(TEXT("GetRuntimeCaptureTransactionIdentity"), GetRuntimeCaptureTransactionIdentity());
        writer->WriteValue(TEXT("GetRuntimeCameraCutAppliedToCompletedCapture"), GetRuntimeCameraCutAppliedToCompletedCapture());
        writer->WriteValue(TEXT("GetRuntimeCapturePreExposure"), GetRuntimeCapturePreExposure());
        writer->WriteValue(TEXT("GetRuntimeCaptureExposureScale"), GetRuntimeCaptureExposureScale());
        writer->WriteValue(TEXT("GetRuntimeLumenRawConfigurationValid"), GetRuntimeLumenRawConfigurationValid());
        writer->WriteValue(TEXT("GetRuntimeLumenRawViewObserved"), GetRuntimeLumenRawViewObserved());
        writer->WriteValue(TEXT("GetRuntimeCompletedCaptureHasPixels"), GetRuntimeCompletedCaptureHasPixels());
        writer->WriteValue(TEXT("GetRuntimeCalibratedOffAxisProjectionValid"), GetRuntimeCalibratedOffAxisProjectionValid());
        writer->WriteValue(TEXT("GetRuntimeCaptureWorldPaused"), GetRuntimeCaptureWorldPaused());
        writer->WriteValue(TEXT("GetRuntimeCaptureWorldTimeSeconds"), GetRuntimeCaptureWorldTimeSeconds());
        writer->WriteValue(TEXT("GetRuntimeEffectiveProjectionMatrixCsv"), GetRuntimeEffectiveProjectionMatrixCsv());
        writer->WriteValue(TEXT("GetRuntimeEffectiveProjectionWidth"), GetRuntimeEffectiveProjectionWidth());
        writer->WriteValue(TEXT("GetRuntimeEffectiveProjectionHeight"), GetRuntimeEffectiveProjectionHeight());
        writer->WriteObjectEnd();
        writer->Close();
        SpFuncDataBundle result;
        result.info_ = TCHAR_TO_UTF8(*json);
        return result;
    });

    SpFuncComponent->registerFunc("read_pixels", [this](SpFuncDataBundle& args) -> SpFuncDataBundle {
        SpFuncDataBundle return_values;
        SpPackedArray packed_array;
        if (BufferingMode == ESpBufferingMode::SingleBuffered) {
            packed_array = readPixelsSingleBuffered();
        } else if (BufferingMode == ESpBufferingMode::DoubleBuffered) {
            packed_array = readPixelsDoubleBuffered();
        } else if (BufferingMode == ESpBufferingMode::TripleBuffered) {
            packed_array = readPixelsTripleBuffered();
        } else {
            SP_ASSERT(false);
        }
        Std::insert(return_values.packed_arrays_, "data", std::move(packed_array));
        return return_values;
    });

    is_initialized_ = true;
    bIsInitialized = true;

    SetVisibility(true); // enable rendering to texture
}

void USpSceneCaptureComponent2D::Terminate()
{
    if (!IsInitialized()) {
        return;
    }

    SetVisibility(false); // disable rendering to texture

    // unregister SpFuncs
    SpFuncComponent->unregisterFunc("enqueue_copy");
    SpFuncComponent->unregisterFunc("read_pixels");
    SpFuncComponent->unregisterFunc("begin_clid_mean");
    SpFuncComponent->unregisterFunc("clid_evidence");
    ENQUEUE_RENDER_COMMAND(SpCancelMean)([this](FRHICommandListImmediate&) {
        GSpMeanBlocks.Remove(this);
    });

    // Remove game-thread producers first, then publish extension inactivity.
    // FlushRenderingCommands is the ownership boundary: all scene-view-
    // extension and explicit readback commands that captured this component,
    // its target resource, buffers, or destinations finish before any of that
    // state is released below.
    if (bPrintFrameTimeEveryFrame || bReadPixelsEveryFrame) {
        FCoreDelegates::OnBeginFrame.Remove(begin_frame_handle_);
        begin_frame_handle_.Reset();
    }
    if (bReadPixelsEveryFrame) {
        FCoreDelegates::OnEndFrame.Remove(end_frame_handle_);
        end_frame_handle_.Reset();
    }
    if (scene_view_extension_) {
        scene_view_extension_->deactivate_GameThread();
    }
    renderer_pre_exposure_latch_.invalidate_GameThread();
    FlushRenderingCommands();

    is_initialized_ = false;
    bIsInitialized = false;

    // deallocate readback buffers
    num_readbacks_pending_ = 0;
    readback_primed_ = false;
    readback_enqueue_index_ = 0;
    readback_buffers_ = {nullptr, nullptr};
    readback_capture_metadata_ = {FSpCaptureMetadata(), FSpCaptureMetadata()};
    clid_snapshot_state_.store(ECLIDSnapshotState::Empty);
    clid_capture_submission_pending_.store(false);
    clid_render_only_submission_.store(false);
    render_only_fence_.SafeRelease();
    armed_view_submission_identity_.store(0);
    invalidateCompletedCaptureMetadata();

    // deallocate memory
    scratchpad_.clear();
    if (shared_memory_region_) {
        SpFuncComponent->unregisterSharedMemoryView(shared_memory_view_);
        shared_memory_view_ = SpArraySharedMemoryView();
        shared_memory_region_ = nullptr;
    }

    bAlwaysPersistRenderingState = false;
    scene_view_extension_ = nullptr;

    ShowOnlyActors.Empty();
    HiddenActors.Empty();

    if (material_instance_dynamic_) {
        PostProcessSettings.RemoveBlendable(material_instance_dynamic_);
    }

    TextureTarget = nullptr;
}

const FRenderTarget* USpSceneCaptureComponent2D::getCaptureRenderTarget_GameThread() const
{
    return TextureTarget ? TextureTarget->GameThread_GetRenderTargetResource() : nullptr;
}

bool USpSceneCaptureComponent2D::IsInitialized()
{
    return is_initialized_;
}

void USpSceneCaptureComponent2D::ConfigureCLIDIsolation()
{
    // CLID captures must not retain temporal state from the previous light state.
    bAlwaysPersistRenderingState = false;
    bCameraCutThisFrame = true;
    PostProcessSettings.bOverride_DynamicGlobalIlluminationMethod = true;
    PostProcessSettings.DynamicGlobalIlluminationMethod = EDynamicGlobalIlluminationMethod::None;
    PostProcessSettings.bOverride_ReflectionMethod = true;
    PostProcessSettings.ReflectionMethod = EReflectionMethod::None;
    SetShowFlagSettings(getCLIDIsolationShowFlagSettings());
}

void USpSceneCaptureComponent2D::ConfigureCLIDRawLinearCapture()
{
    // Raw CLID input is complete scene color. It must never inherit the
    // lighting-only isolation settings or the final-tone preview component.
    clid_raw_linear_capture_configured_ = true;
    lumen_raw_linear_capture_configured_ = false;
    CaptureSource = ESceneCaptureSource::SCS_SceneColorHDR;
    NumChannelsPerPixel = 4;
    ChannelDataType = ESpArrayDataType::Float16;
    bOverrideTextureRenderTargetFormat = true;
    TextureRenderTargetFormat = ETextureRenderTargetFormat::RTF_RGBA16f;
    bOverrideTextureRenderTargetSRGB = true;
    bTextureRenderTargetSRGB = false;
    bOverrideTextureRenderTargetForceLinearGamma = true;
    bTextureRenderTargetForceLinearGamma = true;
    bOverrideTextureRenderTargetGamma = true;
    TextureRenderTargetGamma = 1.0f;
    Material = nullptr;
    PostProcessBlendWeight = 0.0f;
    PostProcessSettings.WeightedBlendables.Array.Empty();
    PostProcessSettings.bOverride_AutoExposureMethod = true;
    PostProcessSettings.AutoExposureMethod = EAutoExposureMethod::AEM_Manual;
    bAlwaysPersistRenderingState = false;
    bCameraCutThisFrame = true;
    bCaptureEveryFrame = false;
    bCaptureOnMovement = false;
    bReadPixelData = true;
    BufferingMode = ESpBufferingMode::SingleBuffered;
    bUseSceneViewExtension = true;
    SetShowFlagSettings(getCLIDRawShowFlagSettings());
}

void USpSceneCaptureComponent2D::ConfigureLumenRawLinearCapture()
{
    ConfigureCLIDRawLinearCapture();
    lumen_raw_linear_capture_configured_ = true;
    bAlwaysPersistRenderingState = true;
    bCameraCutThisFrame = false;
    PostProcessBlendWeight = 1.0f;
    PostProcessSettings.bOverride_DynamicGlobalIlluminationMethod = true;
    PostProcessSettings.DynamicGlobalIlluminationMethod = EDynamicGlobalIlluminationMethod::Lumen;
    PostProcessSettings.bOverride_ReflectionMethod = true;
    PostProcessSettings.ReflectionMethod = EReflectionMethod::Lumen;
    // Capture source remains pre-tonemap scene color. Only lighting history is
    // retained; EyeAdaptation, AA, motion blur and tone mapping remain disabled.
}

void USpSceneCaptureComponent2D::ConfigureCalibratedOffAxisProjection(
    float FxPixels, float FyPixels, float CxPixels, float CyPixels,
    int32 ImageWidth, int32 ImageHeight, float NearPlaneCm)
{
    SP_ASSERT(FMath::IsFinite(FxPixels) && FxPixels > 0.0f);
    SP_ASSERT(FMath::IsFinite(FyPixels) && FyPixels > 0.0f);
    SP_ASSERT(FMath::IsFinite(CxPixels) && FMath::IsFinite(CyPixels));
    SP_ASSERT(ImageWidth > 0 && ImageHeight > 0);
    SP_ASSERT(FMath::IsFinite(NearPlaneCm) && NearPlaneCm > 0.0f);
    calibrated_fx_pixels_ = FxPixels;
    calibrated_fy_pixels_ = FyPixels;
    calibrated_cx_pixels_ = CxPixels;
    calibrated_cy_pixels_ = CyPixels;
    calibrated_image_width_ = ImageWidth;
    calibrated_image_height_ = ImageHeight;
    calibrated_near_plane_cm_ = NearPlaneCm;
    CustomProjectionMatrix = FMatrix(
        FPlane(2.0f * FxPixels / ImageWidth, 0.0f, 0.0f, 0.0f),
        FPlane(0.0f, 2.0f * FyPixels / ImageHeight, 0.0f, 0.0f),
        // UE maps NDC to raster as x=W*(x_ndc/2+.5),
        // y=H*(.5-y_ndc/2). OpenCV K uses continuous pixel-center
        // coordinates, so the optical axis must map to (CxPixels,CyPixels).
        FPlane(2.0f * CxPixels / ImageWidth - 1.0f,
               1.0f - 2.0f * CyPixels / ImageHeight, 0.0f, 1.0f),
        FPlane(0.0f, 0.0f, NearPlaneCm, 0.0f));
    bUseCustomProjectionMatrix = true;
    calibrated_projection_configured_ = true;
}

bool USpSceneCaptureComponent2D::GetRuntimeCalibratedOffAxisProjectionValid()
{
    if (!calibrated_projection_configured_ || !bUseCustomProjectionMatrix ||
            Width != calibrated_image_width_ || Height != calibrated_image_height_) {
        return false;
    }
    const FMatrix expected(
        FPlane(2.0f * calibrated_fx_pixels_ / calibrated_image_width_, 0, 0, 0),
        FPlane(0, 2.0f * calibrated_fy_pixels_ / calibrated_image_height_, 0, 0),
        FPlane(2.0f * calibrated_cx_pixels_ / calibrated_image_width_ - 1.0f,
               1.0f - 2.0f * calibrated_cy_pixels_ / calibrated_image_height_, 0, 1),
        FPlane(0, 0, calibrated_near_plane_cm_, 0));
    return CustomProjectionMatrix.Equals(expected, 1.e-6f);
}

void USpSceneCaptureComponent2D::observeEffectiveProjection_RenderThread(
    const FSceneView& view)
{
    const uint64 identity = view.GetSceneCaptureViewSubmissionIdentity();
    if (identity == 0) {
        return;
    }
    const FMatrix matrix = view.ViewMatrices.GetProjectionMatrix();
    for (int32 row = 0; row < 4; ++row) {
        for (int32 column = 0; column < 4; ++column) {
            effective_projection_matrix_.at(row * 4 + column).store(
                matrix.M[row][column], std::memory_order_relaxed);
        }
    }
    effective_projection_width_.store(view.UnscaledViewRect.Width(), std::memory_order_relaxed);
    effective_projection_height_.store(view.UnscaledViewRect.Height(), std::memory_order_relaxed);
    effective_projection_view_submission_identity_.store(identity, std::memory_order_release);
}

FString USpSceneCaptureComponent2D::GetRuntimeEffectiveProjectionMatrixCsv()
{
    const uint64 completed = completed_view_submission_identity_.load(std::memory_order_acquire);
    if (completed == 0 || effective_projection_view_submission_identity_.load(
            std::memory_order_acquire) != completed) {
        return FString();
    }
    FString result;
    for (int32 index = 0; index < 16; ++index) {
        if (index != 0) result += TEXT(",");
        result += FString::SanitizeFloat(effective_projection_matrix_.at(index).load());
    }
    return result;
}

int32 USpSceneCaptureComponent2D::GetRuntimeEffectiveProjectionWidth()
{
    return GetRuntimeEffectiveProjectionMatrixCsv().IsEmpty() ? 0 :
        effective_projection_width_.load();
}

int32 USpSceneCaptureComponent2D::GetRuntimeEffectiveProjectionHeight()
{
    return GetRuntimeEffectiveProjectionMatrixCsv().IsEmpty() ? 0 :
        effective_projection_height_.load();
}

void USpSceneCaptureComponent2D::SetCaptureWorldPaused(bool Paused)
{
    SP_ASSERT(GetWorld());
    UGameplayStatics::SetGamePaused(GetWorld(), Paused);
}

bool USpSceneCaptureComponent2D::GetRuntimeCaptureWorldPaused()
{
    SP_ASSERT(GetWorld());
    return UGameplayStatics::IsGamePaused(GetWorld());
}

float USpSceneCaptureComponent2D::GetRuntimeCaptureWorldTimeSeconds()
{
    SP_ASSERT(GetWorld());
    return GetWorld()->GetTimeSeconds();
}

bool USpSceneCaptureComponent2D::GetRuntimeLumenRawConfigurationValid()
{
    return isRawLinearFormatValid() && lumen_raw_linear_capture_configured_ &&
        bAlwaysPersistRenderingState && PostProcessBlendWeight == 1.0f &&
        PostProcessSettings.bOverride_DynamicGlobalIlluminationMethod &&
        PostProcessSettings.DynamicGlobalIlluminationMethod == EDynamicGlobalIlluminationMethod::Lumen &&
        PostProcessSettings.bOverride_ReflectionMethod &&
        PostProcessSettings.ReflectionMethod == EReflectionMethod::Lumen &&
        GetRuntimeManualExposureConfigured() &&
        GetShowFlagSettings() == getCLIDRawShowFlagSettings();
}

void USpSceneCaptureComponent2D::observeLumenRawView_RenderThread(const FSceneView& view)
{
    lumen_raw_view_observed_.store(view.State != nullptr &&
        view.FinalPostProcessSettings.DynamicGlobalIlluminationMethod == EDynamicGlobalIlluminationMethod::Lumen &&
        view.FinalPostProcessSettings.ReflectionMethod == EReflectionMethod::Lumen &&
        view.Family->EngineShowFlags.LumenGlobalIllumination &&
        view.Family->EngineShowFlags.LumenReflections &&
        !view.Family->EngineShowFlags.EyeAdaptation &&
        !view.Family->EngineShowFlags.Tonemapper);
}

bool USpSceneCaptureComponent2D::GetRuntimeLumenRawViewObserved()
{
    return lumen_raw_view_observed_.load();
}

void USpSceneCaptureComponent2D::PrepareCLIDCapture(int64 CaptureTransactionIdentity)
{
    SP_ASSERT(CaptureTransactionIdentity >= 0);
    // The production CLID contract is deliberately serialized. Buffered
    // modes have frame-driven copy timing and are not accepted for evidence-
    // bearing submissions until they have a dedicated queued-submission API.
    SP_ASSERT(BufferingMode == ESpBufferingMode::SingleBuffered);
    SP_ASSERT(bReadPixelData);
    // Unsupported queued CLID submissions fail before CaptureScene can render
    // pixels under metadata belonging to a later request.
    SP_ASSERT(!clid_capture_submission_pending_.exchange(true));
    if (clid_raw_linear_capture_configured_) {
        const ECLIDSnapshotState previous_snapshot_state =
            clid_snapshot_state_.exchange(ECLIDSnapshotState::Empty);
        SP_ASSERT(previous_snapshot_state == ECLIDSnapshotState::Empty ||
            previous_snapshot_state == ECLIDSnapshotState::Consumed);
    }
    clid_render_only_submission_.store(false, std::memory_order_release);
    bCameraCutThisFrame = !lumen_raw_linear_capture_configured_;
    lumen_raw_view_observed_.store(false);
    submitted_capture_metadata_ = FSpCaptureMetadata();
    submitted_capture_metadata_.CaptureSerial = ++next_capture_serial_;
    submitted_capture_metadata_.CaptureTransactionIdentity = CaptureTransactionIdentity;
    const uint64 view_submission_identity =
        GNextSpViewSubmissionIdentity.fetch_add(1, std::memory_order_acq_rel);
    SP_ASSERT(view_submission_identity != 0);
    submitted_capture_metadata_.ViewSubmissionIdentity = view_submission_identity;
    armed_view_submission_identity_.store(
        view_submission_identity, std::memory_order_release);
    SP_ASSERT(scene_view_extension_);
    scene_view_extension_->armViewSubmissionIdentity_GameThread(
        view_submission_identity);
    SP_ASSERT(renderer_pre_exposure_latch_.arm_GameThread(
        submitted_capture_metadata_.CaptureSerial, view_submission_identity));
}

void USpSceneCaptureComponent2D::PrepareCLIDRenderOnlyCapture(int64 CaptureTransactionIdentity)
{
    SP_ASSERT(BufferingMode == ESpBufferingMode::SingleBuffered);
    SP_ASSERT(clid_raw_linear_capture_configured_);
    SP_ASSERT(!bReadPixelsEveryFrame);
    PrepareCLIDCapture(CaptureTransactionIdentity);
    render_only_fence_ = RHICreateGPUFence(TEXT("SpRenderOnlyCapture"));
    SP_ASSERT(render_only_fence_.IsValid());
    clid_render_only_submission_.store(true, std::memory_order_release);
}

bool USpSceneCaptureComponent2D::CompleteCLIDRenderOnlyCapture()
{
    SP_ASSERT(clid_render_only_submission_.load(std::memory_order_acquire));
    SP_ASSERT(clid_capture_submission_pending_.load(std::memory_order_acquire));
    const FSpCaptureMetadata expected_metadata = snapshotSubmittedCaptureMetadata();
    const FGPUFenceRHIRef fence = render_only_fence_;
    ENQUEUE_RENDER_COMMAND(SpCompleteRenderOnlyCapture)(
        [this, expected_metadata, fence](FRHICommandListImmediate& command_list) {
            ECLIDSnapshotState expected_state = ECLIDSnapshotState::Enqueued;
            const FSpCaptureMetadata metadata = readback_capture_metadata_.at(0);
            // Wait for the exact-output fence without staging or mapping pixels.
            command_list.SubmitAndBlockUntilGPUIdle();
            const bool valid = fence.IsValid() && fence->Poll() &&
                clid_snapshot_state_.compare_exchange_strong(
                    expected_state, ECLIDSnapshotState::Consumed, std::memory_order_acq_rel) &&
                metadata.CaptureSerial == expected_metadata.CaptureSerial &&
                metadata.CaptureTransactionIdentity == expected_metadata.CaptureTransactionIdentity &&
                metadata.ViewSubmissionIdentity == expected_metadata.ViewSubmissionIdentity &&
                metadata.EngineFrameIdentity >= 0;
            if (valid) {
                runtime_readback_row_pitch_bytes_.store(0);
                runtime_readback_buffer_height_.store(0);
                publishCompletedCaptureMetadata(metadata, false);
            } else {
                clid_snapshot_state_.store(ECLIDSnapshotState::Ambiguous, std::memory_order_release);
                invalidateCompletedCaptureMetadata();
                clid_capture_submission_pending_.store(false, std::memory_order_release);
                armed_view_submission_identity_.store(0, std::memory_order_release);
            }
        });
    FlushRenderingCommands();
    const bool valid = completed_capture_serial_.load() == expected_metadata.CaptureSerial;
    clid_render_only_submission_.store(false, std::memory_order_release);
    render_only_fence_.SafeRelease();
    return valid;
}

bool USpSceneCaptureComponent2D::GetRuntimeCompletedCaptureHasPixels()
{
    return completed_capture_has_pixels_.load(std::memory_order_acquire);
}

uint64 USpSceneCaptureComponent2D::GetSceneCaptureViewSubmissionIdentity() const
{
    return clid_capture_submission_pending_.load(std::memory_order_acquire) ?
        armed_view_submission_identity_.load(std::memory_order_acquire) : 0;
}

float USpSceneCaptureComponent2D::GetRuntimeFOVAngle()
{
    return FOVAngle;
}

int32 USpSceneCaptureComponent2D::GetRuntimeWidth()
{
    return Width;
}

int32 USpSceneCaptureComponent2D::GetRuntimeHeight()
{
    return Height;
}

bool USpSceneCaptureComponent2D::GetRuntimeAlwaysPersistRenderingState()
{
    return bAlwaysPersistRenderingState;
}

bool USpSceneCaptureComponent2D::GetRuntimeCameraCutThisFrame()
{
    return bCameraCutThisFrame;
}

bool USpSceneCaptureComponent2D::GetRuntimeDynamicGlobalIlluminationDisabled()
{
    return PostProcessSettings.bOverride_DynamicGlobalIlluminationMethod &&
        PostProcessSettings.DynamicGlobalIlluminationMethod == EDynamicGlobalIlluminationMethod::None;
}

bool USpSceneCaptureComponent2D::GetRuntimeReflectionDisabled()
{
    return PostProcessSettings.bOverride_ReflectionMethod &&
        PostProcessSettings.ReflectionMethod == EReflectionMethod::None;
}

bool USpSceneCaptureComponent2D::GetRuntimeCLIDIsolationShowFlagsConfigured()
{
    const TArray<FEngineShowFlagsSetting> expected = getCLIDIsolationShowFlagSettings();
    const TArray<FEngineShowFlagsSetting>& actual = GetShowFlagSettings();
    return actual == expected;
}

bool USpSceneCaptureComponent2D::GetRuntimeCLIDRawConfigurationValid()
{
    return isRawLinearFormatValid() && !lumen_raw_linear_capture_configured_ &&
        PostProcessBlendWeight == 0.0f && !bAlwaysPersistRenderingState;
}

bool USpSceneCaptureComponent2D::isRawLinearFormatValid()
{
    const bool texture_valid = TextureTarget == nullptr ||
        (TextureTarget->GetFormat() == PF_FloatRGBA &&
         GPixelFormats[TextureTarget->GetFormat()].BlockBytes == 8);
    return clid_raw_linear_capture_configured_ &&
        CaptureSource == ESceneCaptureSource::SCS_SceneColorHDR &&
        NumChannelsPerPixel == 4 && ChannelDataType == ESpArrayDataType::Float16 &&
        bOverrideTextureRenderTargetFormat &&
        TextureRenderTargetFormat == ETextureRenderTargetFormat::RTF_RGBA16f &&
        bOverrideTextureRenderTargetSRGB && !bTextureRenderTargetSRGB &&
        bOverrideTextureRenderTargetForceLinearGamma && bTextureRenderTargetForceLinearGamma &&
        bOverrideTextureRenderTargetGamma && FMath::IsNearlyEqual(TextureRenderTargetGamma, 1.0f) &&
        Material == nullptr &&
        PostProcessSettings.WeightedBlendables.Array.Num() == 0 &&
        !bCaptureEveryFrame && !bCaptureOnMovement &&
        bReadPixelData &&
        BufferingMode == ESpBufferingMode::SingleBuffered &&
        bUseSceneViewExtension && GetRuntimePreExposureDisabled() && texture_valid;
}

bool USpSceneCaptureComponent2D::GetRuntimeReadPixelData()
{
    return bReadPixelData;
}

FString USpSceneCaptureComponent2D::GetRuntimeCaptureSourceDeclaration()
{
    return CaptureSource == ESceneCaptureSource::SCS_SceneColorHDR ?
        TEXT("SCS_SceneColorHDR") : TEXT("unsupported");
}

FString USpSceneCaptureComponent2D::GetRuntimeRenderTargetFormatDeclaration()
{
    return TextureRenderTargetFormat == ETextureRenderTargetFormat::RTF_RGBA16f ?
        TEXT("RTF_RGBA16f") : TEXT("unsupported");
}

FString USpSceneCaptureComponent2D::GetRuntimePixelFormatDeclaration()
{
    return TextureTarget && TextureTarget->GetFormat() == PF_FloatRGBA ?
        TEXT("PF_FloatRGBA") : TEXT("unsupported");
}

FString USpSceneCaptureComponent2D::GetRuntimeChannelDataTypeDeclaration()
{
    return ChannelDataType == ESpArrayDataType::Float16 ? TEXT("Float16") : TEXT("unsupported");
}

int32 USpSceneCaptureComponent2D::GetRuntimeNumChannelsPerPixel() { return NumChannelsPerPixel; }
bool USpSceneCaptureComponent2D::GetRuntimeRenderTargetSRGB() { return TextureTarget ? TextureTarget->SRGB : bTextureRenderTargetSRGB; }
bool USpSceneCaptureComponent2D::GetRuntimeRenderTargetForceLinearGamma() { return TextureTarget ? TextureTarget->bForceLinearGamma : bTextureRenderTargetForceLinearGamma; }
float USpSceneCaptureComponent2D::GetRuntimeRenderTargetGamma() { return TextureTarget ? TextureTarget->TargetGamma : TextureRenderTargetGamma; }
bool USpSceneCaptureComponent2D::GetRuntimeOverrideTextureRenderTargetFormat() { return bOverrideTextureRenderTargetFormat; }
bool USpSceneCaptureComponent2D::GetRuntimeOverrideTextureRenderTargetSRGB() { return bOverrideTextureRenderTargetSRGB; }
bool USpSceneCaptureComponent2D::GetRuntimeOverrideTextureRenderTargetForceLinearGamma() { return bOverrideTextureRenderTargetForceLinearGamma; }
bool USpSceneCaptureComponent2D::GetRuntimeOverrideTextureRenderTargetGamma() { return bOverrideTextureRenderTargetGamma; }
bool USpSceneCaptureComponent2D::GetRuntimeUseSceneViewExtension() { return bUseSceneViewExtension; }
bool USpSceneCaptureComponent2D::GetRuntimeCaptureEveryFrame() { return bCaptureEveryFrame; }
bool USpSceneCaptureComponent2D::GetRuntimeCaptureOnMovement() { return bCaptureOnMovement; }
float USpSceneCaptureComponent2D::GetRuntimePostProcessBlendWeight() { return PostProcessBlendWeight; }
FString USpSceneCaptureComponent2D::GetRuntimeBufferingModeDeclaration()
{
    return BufferingMode == ESpBufferingMode::SingleBuffered ?
        TEXT("SingleBuffered") : TEXT("unsupported");
}

bool USpSceneCaptureComponent2D::GetRuntimePreExposureDisabled()
{
    // UE 5.5.4 has no r.UsePreExposure CVar. FViewInfo::UpdatePreExposure
    // initializes PreExposure to 1.0 and only changes it when EyeAdaptation is
    // enabled for the view family. SetShowFlagSettings updates this effective
    // component flag synchronously, so this reports the renderer input that
    // actually disables pre-exposure for this capture.
    return !ShowFlags.EyeAdaptation;
}

bool USpSceneCaptureComponent2D::GetRuntimeManualExposureConfigured()
{
    return PostProcessSettings.bOverride_AutoExposureMethod &&
        PostProcessSettings.AutoExposureMethod == EAutoExposureMethod::AEM_Manual;
}

bool USpSceneCaptureComponent2D::GetRuntimePostProcessConfigurationIntentValid()
{
    return PostProcessBlendWeight == 0.0f && Material == nullptr &&
        PostProcessSettings.WeightedBlendables.Array.Num() == 0 &&
        GetShowFlagSettings() == getCLIDRawShowFlagSettings();
}

bool USpSceneCaptureComponent2D::GetRuntimeTemporalStateDisabled()
{
    return !bAlwaysPersistRenderingState &&
        !bCaptureEveryFrame && !bCaptureOnMovement;
}

int32 USpSceneCaptureComponent2D::GetRuntimeReadbackRowPitchBytes()
{
    return runtime_readback_row_pitch_bytes_.load();
}

int32 USpSceneCaptureComponent2D::GetRuntimeReadbackBufferHeight()
{
    return runtime_readback_buffer_height_.load();
}

FString USpSceneCaptureComponent2D::GetRuntimeReadbackOrientationDeclaration()
{
    // Row de-padding preserves the GPU readback order, but that order is not
    // observational proof of image orientation. Packaged asymmetric-chart
    // acceptance must supply that proof.
    return TEXT("unverified_requires_packaged_asymmetric_chart");
}

int64 USpSceneCaptureComponent2D::GetRuntimeEngineFrameIdentity()
{
    return completed_engine_frame_identity_.load();
}

int64 USpSceneCaptureComponent2D::GetRuntimeCaptureSerial()
{
    return completed_capture_serial_.load();
}

int64 USpSceneCaptureComponent2D::GetRuntimeCaptureTransactionIdentity()
{
    return completed_capture_transaction_identity_.load();
}

bool USpSceneCaptureComponent2D::GetRuntimeCameraCutAppliedToCompletedCapture()
{
    return completed_camera_cut_applied_.load();
}

float USpSceneCaptureComponent2D::GetRuntimeCapturePreExposure()
{
    return completed_capture_pre_exposure_.load();
}

float USpSceneCaptureComponent2D::GetRuntimeCaptureExposureScale()
{
    return completed_capture_exposure_scale_.load();
}

void USpSceneCaptureComponent2D::latchRendererPreExposure_RenderThread(
    uint64 view_submission_identity, bool camera_cut_applied,
    float renderer_current_pre_exposure)
{
    renderer_pre_exposure_latch_.observe_RenderThread(
        view_submission_identity,
        static_cast<int64>(GFrameNumberRenderThread),
        camera_cut_applied, renderer_current_pre_exposure);
}

void USpSceneCaptureComponent2D::postRender_RenderThread()
{
    if (BufferingMode != ESpBufferingMode::DoubleBuffered) {
        return;
    }

    SP_ASSERT(num_readbacks_pending_ >= 0);

    if (num_readbacks_pending_ == 0) {
        return;
    }

    if (bReadPixelData) {
        void* dest_ptr = nullptr;
        if (bUseSharedMemory) {
            dest_ptr = shared_memory_view_.data_;
        } else {
            dest_ptr = scratchpad_.data();
        }
        copyPixelsFromStagingToCPU_RenderThread(
            readback_buffers_.at(0).get(), dest_ptr, readback_capture_metadata_.at(0));
        num_readbacks_pending_--;
        SP_ASSERT(num_readbacks_pending_ >= 0);
    }
}

void USpSceneCaptureComponent2D::enqueueCLIDSubmissionSnapshot_RenderThread(
    FRDGBuilder& graph_builder, FRDGTexture* exact_output_texture,
    uint64 view_submission_identity)
{
    // Auxiliary transaction members use the ordinary render-target readback.
    // Their extension exists only to latch the renderer frame identity; they
    // must not enter or invalidate the raw exact-output snapshot state machine.
    if (!clid_raw_linear_capture_configured_) {
        return;
    }
    ECLIDSnapshotState expected_state = ECLIDSnapshotState::Empty;
    const FSpCaptureMetadata capture_metadata = snapshotSubmittedCaptureMetadata();
    if (BufferingMode != ESpBufferingMode::SingleBuffered ||
            !clid_capture_submission_pending_.load(std::memory_order_acquire) ||
            exact_output_texture == nullptr || view_submission_identity == 0 ||
            capture_metadata.CaptureSerial < 0 ||
            capture_metadata.ViewSubmissionIdentity != view_submission_identity ||
            !clid_snapshot_state_.compare_exchange_strong(
                expected_state, ECLIDSnapshotState::Enqueued,
                std::memory_order_acq_rel)) {
        clid_snapshot_state_.store(
            ECLIDSnapshotState::Ambiguous, std::memory_order_release);
        renderer_pre_exposure_latch_.invalidate_RenderThread();
        return;
    }

    FRHIGPUTextureReadback* readback = readback_buffers_.at(0).get();
    if (readback == nullptr ||
            GPixelFormats[exact_output_texture->Desc.Format].BlockBytes !=
                getDeclaredBytesPerPixel(*this) ||
            exact_output_texture->Desc.Format != PF_FloatRGBA) {
        clid_snapshot_state_.store(
            ECLIDSnapshotState::Ambiguous, std::memory_order_release);
        renderer_pre_exposure_latch_.invalidate_RenderThread();
        return;
    }

    readback_capture_metadata_.at(0) =
        joinRendererPreExposure_RenderThread(capture_metadata);
    if (FSpMeanBlock* block = GSpMeanBlocks.Find(this)) {
        const int32 index = block->count->load();
        SP_ASSERT(clid_render_only_submission_.load() == (index < 7));
        exact_output_texture = accumulateMean(graph_builder, exact_output_texture, *block, index);
        block->count->store(index + 1);
        if (index == 7) {
            GSpMeanBlocks.Remove(this);
        }
    }
    if (clid_render_only_submission_.load(std::memory_order_acquire)) {
        auto* parameters = graph_builder.AllocParameters<FSpRenderOnlyCompletionParameters>();
        parameters->Output = exact_output_texture;
        const FGPUFenceRHIRef fence = render_only_fence_;
        graph_builder.AddPass(RDG_EVENT_NAME("SpRenderOnlyCompletion"), parameters,
            ERDGPassFlags::Copy | ERDGPassFlags::NeverCull,
            [fence](FRHICommandList& command_list) {
                command_list.WriteGPUFence(fence);
            });
    } else {
        AddEnqueueCopyPass(graph_builder, readback, exact_output_texture);
    }
}

//  
// callbacks
//

void USpSceneCaptureComponent2D::beginFrameHandler()
{
    if (bPrintFrameTimeEveryFrame) {
        updateFrameTime();
    }

    if (bReadPixelsEveryFrame) {
        if (BufferingMode == ESpBufferingMode::DoubleBuffered) {
            enqueueCopyPixelsDoubleBuffered();
        } else if (BufferingMode == ESpBufferingMode::TripleBuffered) {
            enqueueCopyPixelsTripleBuffered();
        }
    }
}

void USpSceneCaptureComponent2D::endFrameHandler()
{
    if (bReadPixelsEveryFrame) {
        if (BufferingMode == ESpBufferingMode::SingleBuffered) {
            scratchpad_packed_array_ = readPixelsSingleBuffered();
        } else if (BufferingMode == ESpBufferingMode::DoubleBuffered) {
            scratchpad_packed_array_ = readPixelsDoubleBuffered();
        } else if (BufferingMode == ESpBufferingMode::TripleBuffered) {
            scratchpad_packed_array_ = readPixelsTripleBuffered();
        }
    }
}

//
// single-buffered mode
//

SpPackedArray USpSceneCaptureComponent2D::readPixelsSingleBuffered()
{
    SP_ASSERT(!clid_render_only_submission_.load(std::memory_order_acquire));
    SP_ASSERT(completed_capture_serial_.load() < 0 ||
        completed_capture_has_pixels_.load() ||
        clid_capture_submission_pending_.load(std::memory_order_acquire));
    SP_ASSERT(BufferingMode == ESpBufferingMode::SingleBuffered);
    SP_ASSERT(IsInitialized());

    SpPackedArray packed_array = getPackedArray();

    if (bReadPixelData) {
        FRHIGPUTextureReadback* readback = readback_buffers_.at(0).get(); // always use index 0 for SingleBuffered
        SP_ASSERT(readback);

        void* dest_ptr = packed_array.view_;
        SP_ASSERT(dest_ptr);
        if (clid_raw_linear_capture_configured_) {
            // The exact-output hook has already queued the GPU snapshot in the
            // capture's own RDG graph. This command only consumes that staging
            // allocation; it never reads the potentially overwritten target.
            const FSpCaptureMetadata expected_capture_metadata =
                snapshotSubmittedCaptureMetadata();
            ENQUEUE_RENDER_COMMAND(SpReadCLIDSubmissionSnapshot)(
                [this, readback, dest_ptr, expected_capture_metadata](FRHICommandListImmediate& /*command_list*/) {
                    ECLIDSnapshotState expected_state = ECLIDSnapshotState::Enqueued;
                    const FSpCaptureMetadata snapshot_metadata =
                        readback_capture_metadata_.at(0);
                    if (!clid_snapshot_state_.compare_exchange_strong(
                                expected_state, ECLIDSnapshotState::Consumed,
                                std::memory_order_acq_rel) ||
                            snapshot_metadata.CaptureSerial !=
                                expected_capture_metadata.CaptureSerial ||
                            snapshot_metadata.CaptureTransactionIdentity !=
                                expected_capture_metadata.CaptureTransactionIdentity ||
                            snapshot_metadata.ViewSubmissionIdentity !=
                                expected_capture_metadata.ViewSubmissionIdentity) {
                        clid_snapshot_state_.store(
                            ECLIDSnapshotState::Ambiguous,
                            std::memory_order_release);
                        clearPixelDestination(dest_ptr);
                        invalidateCompletedCaptureMetadata();
                        clid_capture_submission_pending_.store(
                            false, std::memory_order_release);
                        armed_view_submission_identity_.store(
                            0, std::memory_order_release);
                        return;
                    }
                    copyPixelsFromStagingToCPU_RenderThread(
                        readback, dest_ptr, snapshot_metadata);
                });
        } else {
            // Transaction-armed auxiliary captures join their renderer
            // observation before publishing the pixels. Unarmed callers keep
            // the existing metadata-free generic behavior.
            FTextureRenderTargetResource* render_target_resource =
                TextureTarget->GameThread_GetRenderTargetResource();
            SP_ASSERT(render_target_resource);
            const FSpCaptureMetadata capture_metadata =
                snapshotSubmittedCaptureMetadata();
            ENQUEUE_RENDER_COMMAND(SpReadPixelsSingleBuffered)(
                [this, readback, render_target_resource, dest_ptr,
                 capture_metadata](FRHICommandListImmediate& command_list) {
                    const FSpCaptureMetadata completed_metadata =
                        capture_metadata.CaptureSerial >= 0 ?
                            joinRendererPreExposure_RenderThread(capture_metadata) :
                            FSpCaptureMetadata();
                    enqueueCopyPixelsFromGPUToStagingAndImmediateFlush_RenderThread(
                        readback, command_list, render_target_resource);
                    copyPixelsFromStagingToCPU_RenderThread(
                        readback, dest_ptr, completed_metadata);
                });
        }

        FlushRenderingCommands();
    }

    return packed_array;
}

//
// double-buffered mode
//

void USpSceneCaptureComponent2D::enqueueCopyPixelsDoubleBuffered()
{
    SP_ASSERT(BufferingMode == ESpBufferingMode::DoubleBuffered);
    SP_ASSERT(IsInitialized());

    if (bReadPixelData) {
        SP_ASSERT(num_readbacks_pending_ >= 0);
        SP_ASSERT(num_readbacks_pending_ == 0);
        num_readbacks_pending_++; // decremented in postRender_RenderThread()

        FTextureRenderTargetResource* render_target_resource = TextureTarget->GameThread_GetRenderTargetResource();
        SP_ASSERT(render_target_resource);

        FRHIGPUTextureReadback* readback = readback_buffers_.at(0).get(); // always use index 0 for DoubleBuffered
        SP_ASSERT(readback);
        const FSpCaptureMetadata capture_metadata = snapshotSubmittedCaptureMetadata();
        ENQUEUE_RENDER_COMMAND(SpEnqueueCopyPixelsFromGPUToStaging)(
            [this, readback, render_target_resource, capture_metadata](FRHICommandListImmediate& rhi_command_list_immediate) {
                readback_capture_metadata_.at(0) =
                    joinRendererPreExposure_RenderThread(capture_metadata);
                enqueueCopyPixelsFromGPUToStagingAndImmediateFlush_RenderThread(readback, rhi_command_list_immediate, render_target_resource);
            });
    }
}

SpPackedArray USpSceneCaptureComponent2D::readPixelsDoubleBuffered()
{
    SP_ASSERT(BufferingMode == ESpBufferingMode::DoubleBuffered);
    return readPixelsImpl();
}

//
// triple-buffered mode
//

void USpSceneCaptureComponent2D::enqueueCopyPixelsTripleBuffered()
{
    SP_ASSERT(BufferingMode == ESpBufferingMode::TripleBuffered);
    SP_ASSERT(IsInitialized());

    if (bReadPixelData) {
        // Two physical slots permit priming plus one in-flight copy. Reject a
        // third enqueue before it can reuse a slot whose pixels are pending.
        SP_ASSERT(num_readbacks_pending_ == 0);
        int prev_index = (readback_enqueue_index_ + 1) % 2;
        int current_index = readback_enqueue_index_;

        FRHIGPUTextureReadback* prev_readback = nullptr;
        FRHIGPUTextureReadback* current_readback = readback_buffers_.at(current_index).get();
        SP_ASSERT(current_readback);

        if (readback_primed_) {
            SP_ASSERT(num_readbacks_pending_ >= 0);
            num_readbacks_pending_++; // decremented in SpEnqueueCopyPixelsTripleBuffered command below
            prev_readback = readback_buffers_.at(prev_index).get();
        }

        FTextureRenderTargetResource* render_target_resource = TextureTarget->GameThread_GetRenderTargetResource();
        SP_ASSERT(render_target_resource);

        void* dest_ptr = nullptr;
        if (bUseSharedMemory) {
            dest_ptr = shared_memory_view_.data_;
        } else {
            dest_ptr = scratchpad_.data();
        }
        const FSpCaptureMetadata capture_metadata = snapshotSubmittedCaptureMetadata();
        ENQUEUE_RENDER_COMMAND(SpEnqueueCopyPixelsTripleBuffered)(
            [this, prev_readback, current_readback, render_target_resource, dest_ptr, prev_index, current_index, capture_metadata](FRHICommandListImmediate& command_list) {
                const FSpCaptureMetadata prev_capture_metadata = readback_capture_metadata_.at(prev_index);
                readback_capture_metadata_.at(current_index) =
                    joinRendererPreExposure_RenderThread(capture_metadata);
                enqueueCopyPixelsFromGPUToStagingAndImmediateFlush_RenderThread(current_readback, command_list, render_target_resource);
                if (prev_readback) {
                    copyPixelsFromStagingToCPU_RenderThread(
                        prev_readback, dest_ptr, prev_capture_metadata);
                    num_readbacks_pending_--;
                    SP_ASSERT(num_readbacks_pending_ >= 0);
                }
            });

        readback_enqueue_index_ = (readback_enqueue_index_ + 1) % 2;
        readback_primed_ = true;
    }
}

SpPackedArray USpSceneCaptureComponent2D::readPixelsTripleBuffered()
{
    SP_ASSERT(BufferingMode == ESpBufferingMode::TripleBuffered);
    return readPixelsImpl();
}

//
// game thread helpers
//

SpPackedArray USpSceneCaptureComponent2D::readPixelsImpl()
{
    SP_ASSERT(!clid_render_only_submission_.load(std::memory_order_acquire));
    SP_ASSERT(completed_capture_serial_.load() < 0 ||
        completed_capture_has_pixels_.load() ||
        clid_capture_submission_pending_.load(std::memory_order_acquire));
    SP_ASSERT(IsInitialized());

    if (bReadPixelData) {
        SP_ASSERT(num_readbacks_pending_ >= 0);
        int64_t spin_wait_iterations = 0;
        while (num_readbacks_pending_ > 0) {
            spin_wait_iterations++;
            if (spin_wait_iterations % 100*1000*1000 == 0) {
                SP_LOG("ERROR: Spin wait in readPixelsImpl() appears to be deadlocked.");
                SP_ASSERT(false);
            }            
        }
        if (bPrintReadbackSpinWaitInfo && spin_wait_iterations > 0) {
            SP_LOG("WARNING: Readback spin-waited for ", spin_wait_iterations, " iterations in readPixelsImpl().");
        }
    }

    SpPackedArray packed_array = getPackedArray();

    if (!bUseSharedMemory && bReadPixelData) {
        SpArrayDataType channel_data_type = Unreal::getEnumValueAs<SpArrayDataType, ESpArrayDataType>(ChannelDataType);
        uint64_t num_bytes = Height*Width*NumChannelsPerPixel*SpArrayDataTypeUtils::getSizeOf(channel_data_type);
        std::memcpy(packed_array.data_.data(), scratchpad_.data(), num_bytes);
    }

    return packed_array;
}

SpPackedArray USpSceneCaptureComponent2D::getPackedArray()
{
    SP_ASSERT(IsInitialized());
    SP_ASSERT(Height >= 0);
    SP_ASSERT(Width >= 0);

    SpArrayDataType channel_data_type = Unreal::getEnumValueAs<SpArrayDataType, ESpArrayDataType>(ChannelDataType);
    uint64_t num_bytes = Height*Width*NumChannelsPerPixel*SpArrayDataTypeUtils::getSizeOf(channel_data_type);

    SpPackedArray packed_array;
    packed_array.shape_ = {static_cast<uint64_t>(Height), static_cast<uint64_t>(Width), static_cast<uint64_t>(NumChannelsPerPixel)}; // explicit cast needed on Windows
    packed_array.data_type_ = channel_data_type;

    if (bUseSharedMemory) {
        packed_array.view_ = shared_memory_view_.data_;
        packed_array.data_source_ = SpArrayDataSource::Shared;
        packed_array.shared_memory_name_ = shared_memory_view_.name_;
        packed_array.shared_memory_usage_flags_ = shared_memory_view_.usage_flags_;
    } else {
        Std::resizeUninitialized(packed_array.data_, num_bytes);
        packed_array.view_ = packed_array.data_.data();
        packed_array.data_source_ = SpArrayDataSource::Internal;
    }

    return packed_array;
}

//
// render thread helpers
//

void USpSceneCaptureComponent2D::enqueueCopyPixelsFromGPUToStagingAndImmediateFlush_RenderThread(FRHIGPUTextureReadback* readback, FRHICommandListImmediate& command_list, FTextureRenderTargetResource* render_target_resource)
{
    SP_ASSERT(readback);
    FRHITexture* src_texture = render_target_resource->GetRenderTargetTexture();
    SP_ASSERT(src_texture);
    SP_ASSERT(GPixelFormats[src_texture->GetFormat()].BlockBytes == getDeclaredBytesPerPixel(*this));
    if (clid_raw_linear_capture_configured_) {
        SP_ASSERT(src_texture->GetFormat() == PF_FloatRGBA);
    }
    command_list.Transition(FRHITransitionInfo(src_texture, ERHIAccess::SRVMask, ERHIAccess::CopySrc));
    readback->EnqueueCopy(command_list, src_texture);
    command_list.ImmediateFlush(EImmediateFlushType::DispatchToRHIThread);
}

void USpSceneCaptureComponent2D::copyPixelsFromStagingToCPU_RenderThread(
    FRHIGPUTextureReadback* readback, void* dest_ptr,
    const FSpCaptureMetadata& capture_metadata)
{
    SP_ASSERT(readback);
    SP_ASSERT(dest_ptr);

    SpArrayDataType channel_data_type = Unreal::getEnumValueAs<SpArrayDataType, ESpArrayDataType>(ChannelDataType);
    uint64_t num_bytes = Height*Width*NumChannelsPerPixel*SpArrayDataTypeUtils::getSizeOf(channel_data_type);
    int32_t bytes_per_pixel = NumChannelsPerPixel*SpArrayDataTypeUtils::getSizeOf(channel_data_type);
    int32_t row_bytes = Width*bytes_per_pixel;

    int32 row_pitch_in_pixels = 0;
    int32 buffer_height = 0;
    void* src_ptr = readback->Lock(
        row_pitch_in_pixels, &buffer_height); // will block until the data is ready

    int32_t src_row_pitch_bytes = row_pitch_in_pixels*bytes_per_pixel;
    runtime_readback_row_pitch_bytes_.store(src_row_pitch_bytes);
    runtime_readback_buffer_height_.store(buffer_height);

    const bool mapped_extent_valid = src_ptr != nullptr &&
        row_pitch_in_pixels >= Width && buffer_height >= Height;
    if (clid_raw_linear_capture_configured_ && !mapped_extent_valid) {
        if (src_ptr != nullptr) {
            readback->Unlock();
        }
        clid_snapshot_state_.store(
            ECLIDSnapshotState::Ambiguous, std::memory_order_release);
        clearPixelDestination(dest_ptr);
        invalidateCompletedCaptureMetadata();
        clid_capture_submission_pending_.store(false, std::memory_order_release);
        armed_view_submission_identity_.store(0, std::memory_order_release);
        return;
    }
    SP_ASSERT(src_ptr);
    SP_ASSERT(row_pitch_in_pixels >= Width);
    SP_ASSERT(buffer_height >= Height);

    if (src_row_pitch_bytes == row_bytes) {
        std::memcpy(dest_ptr, src_ptr, num_bytes);
    } else {
        uint8_t* src = static_cast<uint8_t*>(src_ptr);
        uint8_t* dst = static_cast<uint8_t*>(dest_ptr);
        for (int32_t y = 0; y < Height; y++) {
            std::memcpy(dst + y*row_bytes, src + y*src_row_pitch_bytes, row_bytes);
        }
    }

    readback->Unlock();

    // Publish identity and capture-time evidence only after the corresponding
    // GPU buffer has been copied. Getters can therefore never describe a newer
    // submission than the pixels returned by read_pixels.
    publishCompletedCaptureMetadata(capture_metadata);
}

USpSceneCaptureComponent2D::FSpCaptureMetadata
USpSceneCaptureComponent2D::snapshotSubmittedCaptureMetadata() const
{
    return submitted_capture_metadata_;
}

USpSceneCaptureComponent2D::FSpCaptureMetadata
USpSceneCaptureComponent2D::joinRendererPreExposure_RenderThread(
    const FSpCaptureMetadata& capture_metadata)
{
    const FSpRendererPreExposureLatch::FObservation observation =
        renderer_pre_exposure_latch_.join_RenderThread(
            capture_metadata.CaptureSerial,
            capture_metadata.ViewSubmissionIdentity);
    renderer_pre_exposure_latch_.invalidate_RenderThread();
    if (observation.CaptureSerial == capture_metadata.CaptureSerial &&
            observation.ViewSubmissionIdentity ==
                capture_metadata.ViewSubmissionIdentity) {
        FSpCaptureMetadata joined_capture_metadata = capture_metadata;
        joined_capture_metadata.EngineFrameIdentity =
            observation.RendererFrameIdentity;
        joined_capture_metadata.CameraCutApplied = observation.CameraCutApplied;
        joined_capture_metadata.CapturePreExposure = observation.PreExposure;
        // Derived 1/pre_exposure; this is not a second renderer observation.
        joined_capture_metadata.CaptureExposureScale =
            observation.DerivedExposureScale;
        return joined_capture_metadata;
    }
    // Absence, duplication, mismatch, invalid scalar, unsupported path, or
    // shutdown invalidation returns no identity at all. The CLID consumer then
    // zeroes pixels and invalidates every completed evidence field.
    return FSpCaptureMetadata();
}

void USpSceneCaptureComponent2D::publishCompletedCaptureMetadata(
    const FSpCaptureMetadata& capture_metadata, bool has_pixels)
{
    completed_capture_has_pixels_.store(has_pixels);
    completed_capture_serial_.store(capture_metadata.CaptureSerial);
    completed_capture_transaction_identity_.store(capture_metadata.CaptureTransactionIdentity);
    completed_engine_frame_identity_.store(capture_metadata.EngineFrameIdentity);
    completed_camera_cut_applied_.store(capture_metadata.CameraCutApplied);
    completed_capture_pre_exposure_.store(capture_metadata.CapturePreExposure);
    completed_capture_exposure_scale_.store(capture_metadata.CaptureExposureScale);
    completed_view_submission_identity_.store(capture_metadata.ViewSubmissionIdentity,
                                               std::memory_order_release);
    if (capture_metadata.CaptureSerial >= 0) {
        armed_view_submission_identity_.store(0, std::memory_order_release);
        clid_capture_submission_pending_.store(false);
    }
}

void USpSceneCaptureComponent2D::invalidateCompletedCaptureMetadata()
{
    completed_capture_has_pixels_.store(false);
    runtime_readback_row_pitch_bytes_.store(0);
    runtime_readback_buffer_height_.store(0);
    completed_capture_serial_.store(-1);
    completed_capture_transaction_identity_.store(-1);
    completed_engine_frame_identity_.store(-1);
    completed_camera_cut_applied_.store(false);
    completed_capture_pre_exposure_.store(-1.0f);
    completed_capture_exposure_scale_.store(-1.0f);
    completed_view_submission_identity_.store(0, std::memory_order_release);
}

void USpSceneCaptureComponent2D::clearPixelDestination(void* dest_ptr) const
{
    SP_ASSERT(dest_ptr);
    const uint64_t num_bytes = static_cast<uint64_t>(Height) * Width *
        getDeclaredBytesPerPixel(*this);
    std::memset(dest_ptr, 0, num_bytes);
}

//
// miscellaneous helpers
//

void USpSceneCaptureComponent2D::updateFrameTime()
{
    std::chrono::time_point current_time_point = std::chrono::high_resolution_clock::now();
    double time_delta_seconds = std::chrono::duration<double>(current_time_point - previous_time_point_).count();
    previous_time_deltas_.push_back(time_delta_seconds);
    previous_time_point_ = current_time_point;

    frame_index_++;
    int num_samples_per_print_statement = 100;
    if (frame_index_ % num_samples_per_print_statement == 0) {
        double time_delta_average_seconds = std::accumulate(previous_time_deltas_.begin(), previous_time_deltas_.end(), 0.0) / previous_time_deltas_.size();
        SP_LOG("Time delta (milliseconds): ", 1000.0*time_delta_average_seconds, " (", 1.0/time_delta_average_seconds, " frames per second)");
        frame_index_ = 0;
    }
}
