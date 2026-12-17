# Examples

## `load_image_name_to_filename_api.json` (API format)

Loads `example.png` and saves it under its own file name. `LoadImage` has two
regular outputs (`IMAGE`, `MASK`); the `image` widget value is therefore output
slot `2`, which is connected to `SaveImage.filename_prefix`.

Post it to a running ComfyUI with:

```bash
curl -X POST http://127.0.0.1:8188/prompt \
  -H "Content-Type: application/json" \
  -d "{\"prompt\": $(cat load_image_name_to_filename_api.json)}"
```

## LoRA name → output file name (UI)

1. Add **Load LoRA**, select `abc.safetensors`.
2. Add **Save Image**.
3. Connect `Load LoRA` output `lora_name` (the third socket from the top) to
   the `filename_prefix` input of **Save Image**.
4. Queue the prompt; the image is saved as `abc.safetensors_00001_.png`.
