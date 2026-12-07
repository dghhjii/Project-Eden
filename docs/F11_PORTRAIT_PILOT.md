# F11 pilot — first software checkpoint

512×768 transparent PNG layers, top-left origin; provisional fixed drawing landmarks: center x=256, eye line y=246, nose y=291, mouth y=321, chin y=365, collar y=416, shoulders y=435, waist y=735. Both standard body geometries use the same canvas. These coordinates are an engineering starting point, not visually approved artwork. Validate with original pilot drawings before batch production. Fixed painter order in portraitAssembly.ts: back hair, body, outfit, face, eyes, brows, nose, mouth, front hair, age, ear/face/head accessories.

Software: validated local manifest, independent seeded compatible selection, actual part IDs, four expressions (legacy smile maps to happy), whole outfit selection and background resolution. Real SceneStage uses local pack backgrounds and unsaved-session portrait previews; missing pack or image retains placeholder/legacy assets. Saved-session modular portraits deliberately not enabled until actual IDs have a durable session-scoped SQLite owner. No inference of demographic facts from names. No game provider requests. No raster binaries in Git.

Next: durable presentation profile storage and API, actual player controls, explicit role/age inputs, original aligned pilot art and local pack installation. Then full catalogue per latest main design. No artwork or visual QA claimed.
