# UE 5.5.4 renderer-current pre-exposure hook

`0001-spear-renderer-current-pre-exposure-hook.patch` is the version-controlled
engine side of SPEAR's renderer-current capture evidence contract. It is pinned
to the exact promoted UE 5.5.4 base below. The patch copies a nonzero immutable
submission identity from the exact `USceneCaptureComponent` into its sole
`FSceneView`; unsupported and multi-view paths retain zero. Deferred and mobile
invoke the scalar callback immediately after `FViewInfo::UpdatePreExposure()`
and before `InitRHIResources()` constructs the view uniform buffer.

## Pinned base identity

The reviewed local source reports:

- branch `++UE5+Release-5.5`
- changelist `40574608`
- compatible changelist `37670630`
- promoted build, non-licensee

SHA-256 values of every patched base file, before patch application:

```text
b75e9d03aaa9c74bc0986ebac4e6beafda1612475bbb95a895446b05c80de8e0  Engine/Source/Runtime/Engine/Public/SceneViewExtension.h
ee22d3fcf1a9698d87d83d7aa6381a730a1d7e40d93c2e7304638d5a7f75e2e6  Engine/Source/Runtime/Engine/Public/SceneView.h
3fb000d4473d434f1d61080da331733ecd7f2a3b69381e859b73be6210803320  Engine/Source/Runtime/Engine/Classes/Components/SceneCaptureComponent.h
5ee76afc4793f4fb0f5e6151512a3f1810dacb9965e131954a887591394b6078  Engine/Source/Runtime/Renderer/Private/SceneCaptureRendering.cpp
4f546dd4980504cf93ba6cc7f631d240dced375cab3e749f363792ea166483e2  Engine/Source/Runtime/Renderer/Private/SceneVisibility.cpp
0215104da999fe98e41e76e0f4b1828b4dd862f617a8f33ab96f18d12c38cf5d  Engine/Source/Runtime/Renderer/Private/MobileShadingRenderer.cpp
```

From the repository root, verify a candidate engine without changing it:

```sh
sed -n '1,80p' "$UE55_ROOT/Engine/Build/Build.version"
sha256sum \
  "$UE55_ROOT/Engine/Source/Runtime/Engine/Public/SceneViewExtension.h" \
  "$UE55_ROOT/Engine/Source/Runtime/Engine/Public/SceneView.h" \
  "$UE55_ROOT/Engine/Source/Runtime/Engine/Classes/Components/SceneCaptureComponent.h" \
  "$UE55_ROOT/Engine/Source/Runtime/Renderer/Private/SceneCaptureRendering.cpp" \
  "$UE55_ROOT/Engine/Source/Runtime/Renderer/Private/SceneVisibility.cpp" \
  "$UE55_ROOT/Engine/Source/Runtime/Renderer/Private/MobileShadingRenderer.cpp"
patch --dry-run -p1 -d "$UE55_ROOT" < \
  editor/ue5.5.4-patches/0001-spear-renderer-current-pre-exposure-hook.patch
```

The `SpUnrealTypes` plugin deliberately fails compilation when the patch marker
or exact UE version is absent. A missing callback can therefore never silently
turn a configured/manual exposure value into renderer-observed evidence.

Patch application, engine/plugin builds, Unreal execution, and packaged
verification are Experimenter-owned operations. Builder-side tests only verify
the patch anchors/order and the standalone atomic serial-latch contract.
