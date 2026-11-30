# Visual realism research — candidate pipeline

Status: evidence-informed proposal, not a benchmark result or art direction decision.

References:
- Labster official hardware recommendations: https://help.labster.com/en/articles/1077008-can-my-device-run-labster-simulations (4 GB RAM, Intel UHD 600 or higher; online).
- PraxiLabs historical requirements: https://praxilabs.com/upload/en/simple-user-guide.pdf (4 GB RAM, 512 MB dedicated graphics, online loading; not proof for HD 4000).
- PhET offline: https://phet.colorado.edu/en/offline-access (pedagogical interactions reference, not a 3D visual ceiling).
- Portal 2: https://store.steampowered.com/app/620/Portal_2/ (older 3D reference; Intel HD 2000 minimum published; no guarantee of our target frame rate).
- Intel legacy driver: https://www.intel.com/content/www/us/en/support/articles/000005733/graphics.html
- Unity URP optimization: https://docs.unity.cn/6000.1/Documentation/Manual/urp/configure-for-better-performance.html
- Babylon.js optimization: https://doc.babylonjs.com/features/featuresDeepDive/scene/optimize_your_scene/
- Blender baking: https://docs.blender.org/manual/en/latest/render/cycles/baking.html
- glTF optimization: https://github.com/zeux/meshoptimizer/tree/master/gltf

Candidate minimum profile: compact interactive 3D room, fixed architecture with baked light, optimized physically plausible materials, realistic instrument geometry where manipulated, fake/cheap glass and liquid effects driven by scientific state, limited dynamic lighting, pre-baked reflection environment. Aim at high perceived realism rather than cinematic rendering. Native resolution for instructional UI; test 3D render scale below native if necessary. Do not select an aesthetic, engine or guarantee frame rate until design and hardware tests. 
