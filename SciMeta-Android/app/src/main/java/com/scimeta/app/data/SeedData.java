package com.scimeta.app.data;

import com.scimeta.app.domain.model.Publication;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.TimeUnit;

final class SeedData {

    private SeedData() { }

    static List<Publication> build() {
        long now = System.currentTimeMillis();
        List<Publication> list = new ArrayList<>();
        int i = 0;

        list.add(make(i++, now, "Reasoning with Sampling: Cutting at Decision Points",
                "Felix Zhou, Anay Mehrotra, Quanquan C. Liu",
                "A sampler needs to mix to the power distribution, which requires moving between modes of the target distribution. We introduce an entropy-based algorithm that uses next-token entropy as a proxy to identify key decision points and resample from those positions, improving reasoning over uniformly chosen cuts.",
                "Artificial Intelligence", 0.91, 2026, "10.48550/arXiv.2605.30327",
                "pdf", "en", Arrays.asList("reasoning", "sampling", "entropy", "agent"), 34));

        list.add(make(i++, now, "VideoMLA: Low-Rank Latent KV Cache for Autoregressive Video Diffusion",
                "Hidir Yesiltepe, Jiazhen Hu, Kaan Oktay, Pinar Yanardag",
                "VideoMLA replaces per-head keys and values with a shared low-rank content latent and a shared decoupled 3D-RoPE positional key, reducing per-token KV memory by 92.7 percent at every cached layer while retaining quality at compression ratios where spectral approximation predicts large error.",
                "Machine Learning", 0.94, 2026, "10.48550/arXiv.2605.30351",
                "pdf", "en", Arrays.asList("diffusion", "transformer", "kv cache", "video"), 41));

        list.add(make(i++, now, "Wasserstein Contraction of Coordinate Ascent Variational Inference",
                "Rocco Caprio, Adrien Corenflos, Sam Power",
                "We study contraction in Wasserstein distance of the coordinate ascent variational inference algorithm under a transport-information inequality at the fixed points and a functional smoothness condition. Results are sharp and hold on general smooth manifolds.",
                "Mathematics", 0.88, 2026, "10.48550/arXiv.2605.30253",
                "pdf", "en", Arrays.asList("variational inference", "optimal transport", "convergence"), 27));

        list.add(make(i++, now, "Neural Scaling Laws for Jet Generation",
                "Oz Amram, Darius A. Faroughy, Anna Hallin, Gregor Kasieczka",
                "We explore whether empirical scaling laws hold for particle jet generation. Beyond next-token validation loss we study the sliced Wasserstein distance of five physical quantities, showing it is monotonically related to the loss and serves as a proxy for physics performance.",
                "Physics", 0.90, 2026, "10.48550/arXiv.2605.28940",
                "pdf", "en", Arrays.asList("scaling laws", "particle physics", "generative model"), 38));

        list.add(make(i++, now, "Genetically Aligned Patient Representations Improve Hematological Diagnosis",
                "M. F. Dasdelen, F. Ozlugedik, C. Marr",
                "We align single white blood cell images with chromosomal aberrations and somatic mutations from targeted gene panels. A two-stage strategy combines vision-only pretraining of a transformer aggregator with supervised contrastive genetic alignment on leukemia patients.",
                "Medicine", 0.86, 2026, "10.48550/arXiv.2605.29980",
                "pdf", "en", Arrays.asList("hematology", "multimodal", "diagnosis", "contrastive"), 29));

        list.add(make(i++, now, "Mixing Vector Model for Copolymer Inference via Mixed Integer Linear Programming",
                "Jianshen Zhu, Raveena Rai, Kazuya Haraguchi, Tatsuya Akutsu",
                "A copolymer feature vector is represented as a convex combination of tractable monomer descriptors weighted by the mixing ratio. The representation requires no explicit sequence-class information and remains compatible with MILP-based inverse design.",
                "Chemistry", 0.83, 2026, "10.48550/arXiv.2605.29329",
                "pdf", "en", Arrays.asList("polymer", "inverse design", "milp", "cheminformatics"), 22));

        list.add(make(i++, now, "Applications of Temporal Graph Learning for Predicting Biological Dynamics",
                "Manuel Dileo, Andrea Sottoriva",
                "Cellular states are represented through pseudotime-resolved gene regulatory networks and modelled as evolving graph structures over persistent gene identities, forecasting expression, links and centrality across developmental snapshots.",
                "Biology", 0.87, 2026, "10.48550/arXiv.2605.28659",
                "pdf", "en", Arrays.asList("gene regulation", "temporal graph", "single cell"), 31));

        list.add(make(i++, now, "CRB-Guided Framework Design for Indoor mmWave ISCC Systems",
                "Zhonghao Liu, Yahao Ding, Yinchao Yang, M. Shikh-Bahaei",
                "We characterise the impact of sensing power on range-estimation uncertainty using the Cramer-Rao bound and establish a quantitative relationship among sensing power, model depth and pose prediction error under latency and energy constraints.",
                "Engineering", 0.84, 2026, "10.48550/arXiv.2605.29939",
                "pdf", "en", Arrays.asList("sensing", "mmwave", "resource allocation", "signal processing"), 19));

        list.add(make(i++, now, "Polarization by Default: Auditing Recommendation Bias in Content Curation",
                "Nicolo Pagan, Christopher Barrie, Chris Andrew Bail, Petter Tornberg",
                "A controlled simulation maps content selection biases across three providers on real social datasets using six prompting strategies. Polarization is amplified across all configurations while toxicity handling shows a strong inversion between engagement and information prompts.",
                "Social Sciences", 0.89, 2026, "10.48550/arXiv.2604.15937",
                "pdf", "en", Arrays.asList("polarization", "recommender", "audit", "social media"), 44));

        list.add(make(i++, now, "Some Simple Economics of Verification-Bound Automation",
                "Christian Catalini, Xiang Hui, Jane Wu",
                "We model the transition as the collision of two racing cost curves: an exponentially decaying cost to automate and a biologically bottlenecked cost to verify. The asymmetry widens a measurability gap between execution and affordable oversight.",
                "Economics", 0.81, 2026, "10.48550/arXiv.2602.20946",
                "pdf", "en", Arrays.asList("automation", "verification", "labor", "growth"), 52));

        list.add(make(i++, now, "Probabilistic Bias Adjustment of Seasonal Forecasts with Generative Models",
                "Parsa Gooya, Reinel Sospedra-Alfonso",
                "A conditional variational autoencoder with a generative decoder and a continuous ranked probability score objective produces large calibrated ensembles of bias-adjusted Arctic sea-ice predictions with improved sharpness and spectral power.",
                "Environmental Science", 0.85, 2026, "10.48550/arXiv.2605.29172",
                "pdf", "en", Arrays.asList("climate", "sea ice", "calibration", "ensemble"), 33));

        list.add(make(i++, now, "HEART-Bench: Do Language Agents Exhibit Human-like Psychology?",
                "Weihan Peng, Chenxu Zhang, Bowen Li, Xiaodong Gu",
                "Eleven characters grounded in orthogonal Big Five traits are paired with structured autobiographical memories and evaluated across decision scenarios, testing whether agents consolidate personality and memory into consistent behavioural choices.",
                "Psychology", 0.79, 2026, "10.48550/arXiv.2605.30058",
                "pdf", "en", Arrays.asList("personality", "cognition", "benchmark", "behavior"), 26));

        list.add(make(i++, now, "PEARL: Training Socratic Tutors with Pedagogically Aligned Reinforcement Learning",
                "Qikai Chang, Zhenrong Zhang, Linbo Chen, Jun Du",
                "A controllable student simulator decouples latent cognitive states from response generation, a generative reward model evaluates pedagogical quality and correctness, and a stable multi-objective scheme aggregates normalized advantages across dimensions.",
                "Education", 0.82, 2026, "10.48550/arXiv.2605.29582",
                "pdf", "en", Arrays.asList("tutoring", "pedagogy", "reinforcement learning", "student model"), 24));

        list.add(make(i++, now, "EviLink: Multi-Path Schema Linking with Uncertainty-Guided Evidence Acquisition",
                "Huawei Zheng, Sen Yang, Zhaorui Yang, Dazhen Deng",
                "Schema linking is reframed as uncertainty-aware schema-need inference over multiple plausible query paths, distinguishing required schema items from path-dependent uncertain ones and acquiring evidence only where needed.",
                "Computer Science", 0.92, 2026, "10.48550/arXiv.2605.29670",
                "pdf", "en", Arrays.asList("database", "text-to-sql", "schema linking", "retrieval"), 36));

        Publication extra = make(i, now, "Formalizing Mathematics at Scale",
                "Ahmad Rammal, Niket Patel, Fabian Gloeckle, Julia Kempe",
                "A multi-agent system orchestrates thousands of agents equipped with formal verification tools, dependency-aware scheduling and collaborative version control to translate textbook prose into machine-checked definitions and proofs.",
                "Mathematics", 0.90, 2026, "10.48550/arXiv.2605.29955",
                "txt", "en", Arrays.asList("formal proof", "lean", "verification", "automation"), 47);
        extra.favorite = true;
        list.add(extra);

        Publication fav = list.get(1);
        fav.favorite = true;

        return list;
    }

    private static Publication make(int index, long now, String title, String authors,
                                    String abs, String category, double conf, int year,
                                    String doi, String type, String lang,
                                    List<String> keywords, int refs) {
        Publication p = new Publication();
        p.id = "seed_" + index;
        p.filename = title.toLowerCase().replaceAll("[^a-z0-9]+", "_") + "." + type;
        p.title = title;
        p.authors = new ArrayList<>(Arrays.asList(authors.split(",\\s*")));
        p.abstractText = abs;
        p.keywords = new ArrayList<>(keywords);
        p.category = category;
        p.confidence = conf;
        p.year = year;
        p.doi = doi;
        p.fileType = type;
        p.language = lang;
        p.journal = "arXiv preprint";
        p.addedAt = now - TimeUnit.HOURS.toMillis(index * 7L);
        p.updatedAt = p.addedAt;
        p.order = index;
        p.pageCount = 8 + index;

        HeuristicClassifier.Result r = HeuristicClassifier.classify(title, abs, String.join(" ", keywords));
        p.scores = r.scores;

        for (int i = 0; i < refs; i++) {
            p.references.add("[" + (i + 1) + "] Reference entry " + (i + 1) + " — " + journalFor(i));
        }
        p.sections.add(new Publication.Section("1", "Introduction", 1));
        p.sections.add(new Publication.Section("2", "Method", 1));
        p.sections.add(new Publication.Section("3", "Experiments", 1));
        p.sections.add(new Publication.Section("4", "Conclusion", 1));
        p.entities.add(new Publication.Entity(p.authors.get(0), "PERSON"));
        p.entities.add(new Publication.Entity(keywords.get(0), "CONCEPT"));
        p.summary = abs.length() > 220 ? abs.substring(0, 220) + "…" : abs;
        return p;
    }

    private static String journalFor(int i) {
        String[] venues = {"NeurIPS", "ICML", "ICLR", "Nature Machine Intelligence", "JMLR", "ACL"};
        return venues[i % venues.length];
    }
}