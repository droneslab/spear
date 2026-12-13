// Copyright (c) 2025 The SPEAR Development Team
// Copyright (c) 2022 Intel
#include <cstdio>
#include <vector>
#include <CollisionQueryParams.h>
#include <CollisionShape.h>
#include <Engine/Engine.h>
#include <Engine/World.h>
#include <Engine/HitResult.h>

extern "C" __attribute__((visibility("default"))) int scan(const char* file, double radius, const char* mapName, int xmin, int xmax, int ymin, int ymax, double bottom, double ceiling)
{
    UWorld* w = nullptr;
    for (auto& ctx : GEngine->GetWorldContexts()) {
        if (ctx.WorldType == EWorldType::PIE) w = ctx.World();
    }
    if (!w || w->GetMapName().IsEmpty() || !w->GetMapName().EndsWith(UTF8_TO_TCHAR(mapName))) return -1;
    FCollisionQueryParams q(NAME_None, true);
    auto shape = FCollisionShape::MakeSphere(radius);
    auto clear = [&](FVector a, FVector b) {
        return !w->SweepTestByChannel(a,b,FQuat::Identity,ECC_Visibility,shape,q);
    };
    FILE* out = std::fopen(file,"wb");
    if (!out) return -2;
    using Row = std::vector<std::vector<FVector>>;
    Row previous(xmax-xmin+2);
    for (int y = ymin-1; y <= ymax; y++) {
        Row current(previous.size());
        for (int x = xmin; x <= xmax; x++) {
            int i = x - xmin + 1;
            double top = ceiling, last = 1e6;
            while (top > bottom) {
                FHitResult hit;
                if (!w->LineTraceSingleByChannel(hit,FVector(x*10,y*10,top),FVector(x*10,y*10,bottom),ECC_Visibility,q)) break;
                float z = hit.ImpactPoint.Z;
                top = FMath::Min(top,double(z)) - 5;
                if (hit.ImpactNormal.Z < 0.7 || last - z <= 20) continue;
                FVector p(x*10,y*10,z+100);
                unsigned char bits = 0;
                if (clear(p,p)) {
                    last = z;
                    bits = 1;
                    FHitResult roof;
                    if (w->LineTraceSingleByChannel(roof,p,p+FVector(0,0,1200),ECC_Visibility,q) && roof.ImpactNormal.Z < -0.5) bits |= 8;
                    for (auto& b : current[i-1]) if (FMath::Abs(p.Z-b.Z)<=20 && clear(p,b)) bits |= 2;
                    for (auto& b : previous[i]) if (FMath::Abs(p.Z-b.Z)<=20 && clear(p,b)) bits |= 4;
                    current[i].push_back(p);
                }
                if (y < ymin) continue;
                std::fwrite(&x,4,1,out);
                std::fwrite(&y,4,1,out);
                std::fwrite(&z,4,1,out);
                std::fwrite(&bits,1,1,out);
            }
        }
        previous.swap(current);
        if (std::ferror(out)) { std::fclose(out); return -3; }
    }
    return std::fclose(out);
}
