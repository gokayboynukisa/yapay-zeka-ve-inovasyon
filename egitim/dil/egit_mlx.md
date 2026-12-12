# B planı: aynı eğitim Apple M4'te (mlx-lm)

Windows dizüstü kullanılamazsa aynı veri ve aynı LoRA ayarı Mac'te çalışır. Veri, `birlestir.py` ve `degerlendir.py` ortaktır. M4, RTX 5060'tan belirgin biçimde yavaştır; süreyi 4. adımdaki hesapla ilk dakikalarda ölç.

Gerekenler: 16 GB bellek, adaptörden sonra birleştirme ve GGUF için yaklaşık 35 GB boş disk, priz. Eğitim sırasında görüntü modeli eğitimi gibi ekran kartını kullanan başka iş çalışmamalı.

Bütün komutlar `egitim/dil` klasöründe çalışır.

## 1. Kurulum

```bash
python3 -m venv .venv && .venv/bin/pip install torch==2.11.0 transformers==5.27.1 peft==0.22.0 mlx-lm==0.32.2 sentencepiece==0.2.3 psutil==7.2.2 pydantic==2.14.4
```

## 2. Model ve 4 bit kopyası

```bash
.venv/bin/python indir.py
.venv/bin/mlx_lm.convert --hf-path model/Qwen3-4B --mlx-path model/Qwen3-4B-mlx4 -q --q-bits 4
```

## 3. Veri ve ayar

mlx-lm dosya adlarını `train.jsonl` ve `valid.jsonl` olarak bekler:

```bash
mkdir -p cikti/mlx_veri && cp veri/egitim.jsonl cikti/mlx_veri/train.jsonl && cp veri/dogrulama.jsonl cikti/mlx_veri/valid.jsonl
cat > cikti/lora.yaml <<'YAML'
lora_parameters:
  keys: ["self_attn.q_proj", "self_attn.k_proj", "self_attn.v_proj", "self_attn.o_proj", "mlp.gate_proj", "mlp.up_proj", "mlp.down_proj"]
  rank: 16
  scale: 2.0
  dropout: 0.05
lr_schedule:
  name: cosine_decay
  warmup: 15
  warmup_init: 1.0e-7
  arguments: [2.0e-4, 312, 1.0e-6]
YAML
```

`scale` = alpha / r = 32 / 16. `312` güncelleme sayısıdır: 5.000 örnek / etkin yığın 16 = 1 tur. Daha uzun eğitimde bunu ve aşağıdaki `--iters` değerini aynı oranda artır.

## 4. Eğitim (1 tur)

```bash
caffeinate -is .venv/bin/mlx_lm.lora -c cikti/lora.yaml --model model/Qwen3-4B-mlx4 --train --data cikti/mlx_veri \
  --mask-prompt --num-layers -1 --batch-size 2 --grad-accumulation-steps 8 --iters 2500 \
  --grad-checkpoint --max-seq-length 1024 --optimizer adamw --seed 2053 \
  --steps-per-report 20 --steps-per-eval 500 --val-batches 50 --save-every 250 --adapter-path cikti/mlx_adaptor
```

- **Süre hesabı:** ekrandaki `tok/s` değerine bak. 1 tur yaklaşık 1,76 milyon belirteçtir: saat = 1.760.000 / tok/s / 3600. Süre yetmiyorsa `--iters` ve `312` değerlerini birlikte yarıya indir.
- Bellek yetmezse `--batch-size 1 --grad-accumulation-steps 16 --iters 5000`.
- Yarıda kalırsa komutun sonuna `--resume-adapter-file cikti/mlx_adaptor/adapters.safetensors` ekle ve `--iters` değerinden biten adımları düş. Bu yalnızca ağırlıkları sürdürür; öğrenme hızı takvimi baştan başlar.
- mlx-lm erken durdurma yapmaz. `val` değeri yükselmeye başlarsa `cikti/mlx_adaptor` içindeki en iyi numaralı dosyayı `adapters.safetensors` üzerine kopyala.
- `--mask-prompt` istemi maskeler. Windows betiğinden tek farkı: boş `<think></think>` bloğu da öğretilen bölümde kalır; sunucu bu bloğu istemle verdiği için sonucu etkilemez.

## 5. Birleştir, küçült, teslim et

Adaptör 4 bit kopyaya değil, özgün modele işlenir:

```bash
.venv/bin/mlx_lm.fuse --model model/Qwen3-4B --adapter-path cikti/mlx_adaptor --save-path cikti/SifirKacak-4B-mlx
.venv/bin/python birlestir.py --birlesik cikti/SifirKacak-4B-mlx
```

Çıktı Windows'takiyle aynıdır: `cikti/teslim/SifirKacak-4B-Q4_K_M.gguf` ve `SHA256.txt`. Çalıştırma:

```bash
$(find araclar/bin -name llama-server) -m cikti/teslim/SifirKacak-4B-Q4_K_M.gguf --port 8080 -c 4096 -np 1 --reasoning off
```
