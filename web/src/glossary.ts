// Ported from design_handoff_expert_panel/glossary.jsx — KEEP per handoff README.
// Match case-insensitively against claim/finding text and decorate dotted underline.

export const GLOSSARY: Record<string, string> = {
  H100: "NVIDIA's flagship AI training chip (2022–2024 generation). The benchmark unit for 'how much AI compute does a country have.'",
  H200: "NVIDIA's upgraded H100 with more memory; same export-control treatment.",
  B200: "NVIDIA Blackwell — the 2024–2025 successor to H100, ~2× faster.",
  B300: "A higher-memory variant of B200.",
  H20: "A deliberately throttled H100 NVIDIA designed for the China market under export rules.",
  HBM3e:
    "High-bandwidth memory chips that sit next to AI processors. The actual scarce resource — SK Hynix, Micron, and Samsung are the only producers.",
  HBM: "High-bandwidth memory — specialized stacked DRAM required for AI training.",
  FLOP: "Floating-point operations — the unit used to measure how much computation a model uses.",
  MFU:
    "Model FLOP Utilization — what percentage of a chip's theoretical speed an AI workload actually achieves. 40% is realistic.",
  ASIC: "Application-specific chip — built for one job (e.g. AI inference), unlike a general-purpose GPU.",
  BIS: "Bureau of Industry and Security — the US Commerce Dept. agency that writes export-control rules.",
  EAR: "Export Administration Regulations — the US legal framework restricting tech exports.",
  CFR: "Code of Federal Regulations — where US rules are codified.",
  APA: "Administrative Procedure Act — the law governing how US agencies make rules; can be used to challenge them in court.",
  CUDA: "NVIDIA's software platform — what most AI code is written for. Switching off it is hard.",
  CANN: "Huawei's answer to CUDA. The bottleneck for Ascend chip adoption.",
  Ascend: "Huawei's family of AI chips, designed to substitute for restricted NVIDIA hardware.",
  SMIC: "Semiconductor Manufacturing International Corp. — China's leading chip foundry.",
  TSMC: "Taiwan Semiconductor Manufacturing — the world's leading chip foundry; makes most NVIDIA chips.",
  CXMT: "ChangXin Memory — China's domestic memory-chip maker, racing to compete with HBM.",
  'Tier-1': "Trusted countries under the AI Diffusion Framework — no compute caps.",
  'Tier-2': "Most countries under the AI Diffusion Framework — capped compute imports, must be licensed.",
  'AI Diffusion': "The Jan 2025 BIS rule creating tiered country caps on AI-chip exports.",
  'chip-diffusion rule': "Shorthand for the AI Diffusion Framework — see above.",
  'frontier model': "The largest, most capable AI models (GPT-4, Claude, Gemini class).",
  'foundation model': "A general-purpose AI model trained at scale, used as the base for many applications.",
  'sovereign AI': "National-government-funded AI compute and models — UAE, Saudi, France, etc.",
  'gray-market': "Goods sold through unauthorized channels — restricted chips that physically reach buyers via re-export.",
  hyperscaler: "The biggest cloud companies — AWS, Microsoft Azure, Google Cloud — who buy AI chips at massive scale.",
  'all-reduce': "A networking operation that synchronizes results across many GPUs during training. Slow when done across data centers.",
  distillation: "Compressing a large AI model's capabilities into a smaller, cheaper model.",
  'scaling-law': "Empirical relationships predicting how AI performance improves with more compute and data.",
  'compute overhang': "The idea that AI capability gains may continue even when raw chip access is restricted, via efficiency.",
  DeepSeek: "A Chinese AI lab whose 2024–2025 models matched US frontier performance at far lower cost.",
  Qwen: "Alibaba's open-weight foundation model family.",
  GLM: "Zhipu AI's foundation model family (China).",
  Wassenaar: "A multilateral export-control arrangement; reference point for previous tech-restriction regimes.",
  démarche: "A formal diplomatic protest delivered government-to-government.",
  'end-use verification': "Inspecting where exported chips actually go and how they're used, instead of capping totals upfront.",
  'open-weight': "AI models whose parameters are publicly downloadable, vs. closed API-only models.",
  capex: "Capital expenditure — money spent on long-lived assets (data centers, chips).",
  'unit economics': "Whether a single transaction makes money after all costs — the basic test of a business.",
  'S.4127': "Senate bill 4127 — proposed reform of the AI export-control framework.",
  HALEU: "High-assay low-enriched uranium — the fuel form needed by most advanced reactors. Currently sourced largely from Russia.",
  SMR: "Small Modular Reactor — factory-built nuclear reactors smaller than traditional gigawatt-scale plants.",
  NRC: "Nuclear Regulatory Commission — US agency that licenses commercial reactors.",
};

export function findGlossaryHits(text: string): string[] {
  if (!text) return [];
  const lower = text.toLowerCase();
  const hits: string[] = [];
  for (const term of Object.keys(GLOSSARY)) {
    const idx = lower.indexOf(term.toLowerCase());
    if (idx >= 0) hits.push(term);
  }
  return hits;
}
