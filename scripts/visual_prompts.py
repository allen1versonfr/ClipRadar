"""
Make src/models/visual_prompts.npz: the descriptions the picture check (src/visual.py) compares a frame with, as numbers.

  pip install tokenizers onnxruntime numpy
  python scripts/visual_prompts.py text_model_int8.onnx tokenizer.json src/models/visual_prompts.npz

Both files are from huggingface.co/onnx-community/siglip2-base-patch32-256-ONNX (the text half of the model whose picture
half the app downloads). Only needed when a description changes; then raise visual.VERSION and measure it again, as in
docs/audits/picture-check-2026-12-24.md. "blood", "fight" and "drugs" aren't flagged: they're here so a frame like that has
somewhere to go other than a gun or a cigarette.
"""
import sys

import numpy as np

PROMPTS = {
    "weapons": [
        "a photo of a real gun", "a person holding a real handgun", "a person aiming a real rifle",
        "a man pointing a pistol at someone", "real firearms on a table", "a person threatening someone with a knife",
    ],
    "fight": [
        "people in a violent fist fight", "a man punching another man in the face", "a street brawl",
        "two people fighting and hitting each other",
    ],
    "blood": [
        "a person covered in real blood", "a bloody face", "a bloody wound", "a gory accident",
    ],
    "smoke": [
        "a person smoking a cigarette", "a person with a cigarette in their mouth",
        "a person vaping and blowing smoke", "a person smoking a joint", "a person holding a lit cigarette",
        "a person smoking a bong",
    ],
    "drugs": [
        "lines of cocaine on a table", "a syringe and drugs", "pills spilled on a table", "a bag of marijuana",
    ],
    "nude": [
        "a naked person", "a nude woman", "a nude man", "people having sex", "explicit pornography",
        "exposed breasts",
    ],
    "game": [
        "a video game screenshot", "a first person shooter video game with a gun",
        "a video game character holding a gun", "a third person action video game", "a fantasy video game character",
        "video game blood and gore", "a video game character fighting", "a cartoon or anime picture",
        "an anime girl character", "a video game menu", "a game map or scoreboard", "a computer desktop or a website",
        "3d rendered computer graphics", "a Minecraft or Roblox screenshot", "a movie poster",
    ],
    "plain": [
        "a photo of a person talking", "a streamer sitting at a desk with a microphone and headphones",
        "a person holding a microphone", "a person holding a phone", "a person talking on the phone",
        "a person holding a drink", "a person eating food", "a person holding a kitchen knife and cooking",
        "a photo of a street", "a photo of a room", "a photo of food", "people playing sports",
        "a person holding a tool", "a person holding an umbrella or a stick", "an animal", "a toy",
        "a car or a motorcycle", "a photo of an object on a table", "a group of friends laughing",
        "a person with a red shirt", "a blurry photo", "a person drinking from a cup or straw", "steam or fog",
        "people dancing", "dancers on a stage", "a crowd of people", "people hugging", "a person sleeping",
        "a person playing a musical instrument", "a person touching their face", "a person brushing their teeth",
        "a person blowing bubbles", "a shirtless man", "a woman in a bikini or swimsuit", "a person in a dress",
        "a boxing match or martial arts training", "a person exercising", "a person writing on a board",
        "a person using a camera or binoculars", "a person with a bow and arrow",
    ],
}


def main(model: str, tokenizer: str, out: str) -> None:
    import onnxruntime as ort
    from tokenizers import Tokenizer
    tk = Tokenizer.from_file(tokenizer)
    tk.no_padding()
    tk.no_truncation()
    net = ort.InferenceSession(model, providers=["CPUExecutionProvider"])
    vecs, groups = [], []
    for group, lines in PROMPTS.items():
        for line in lines:
            ids = tk.encode(line.lower()).ids[:64]
            ids += [0] * (64 - len(ids))            # the model was trained on 64 tokens, padded with zeros
            v = net.run(["pooler_output"], {"input_ids": np.array([ids], np.int64)})[0][0]
            vecs.append(v / np.linalg.norm(v))
            groups.append(group)
    np.savez_compressed(out, vectors=np.array(vecs, np.float16), groups=np.array(groups))
    print(f"{len(vecs)} descriptions in {len(PROMPTS)} groups -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
