package com.scimeta.app.data;

import com.scimeta.app.core.config.AppConfig;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Ақылды көптілді лексикалық ML-классификатор (офлайн).
 *
 * ТҮЗЕТУ:
 * 1. Жалған сәйкестіктер жойылды (сөз шекарасы \b + флексиялар).
 * 2. Тілдік маркерлер мен сөз негіздері 3 тілде (EN, RU, KK) кеңейтілді.
 * 3. Нәтиже болмағанда (total = 0) біркелкі үлестірім қайтарылады (Computer Science-ке бұрмаланбайды).
 */
public final class HeuristicClassifier {

    public static final class Result {
        public final String category;
        public final double confidence;
        public final Map<String, Double> scores;

        Result(String category, double confidence, Map<String, Double> scores) {
            this.category = category;
            this.confidence = confidence;
            this.scores = scores;
        }
    }

    private static final Map<String, List<String>> MARKERS = new LinkedHashMap<>();

    static {
        MARKERS.put("Computer Science", Arrays.asList(
                "algorithm", "software", "database", "compiler", "protocol", "programming",
                "bytecode", "cpu", "gpu", "hardware", "concurrency", "cipher", "encryption",
                "computing", "architecture", "data structure", "computer science", "software engineering",
                "алгоритм", "программ", "база", "компилятор", "программир", "вычислени", "дерекқор", "бағдарлама"));

        MARKERS.put("Artificial Intelligence", Arrays.asList(
                "ai", "agent", "reasoning", "planning", "ontology", "heuristics", "llm", "gpt", "nlp", "chatbot",
                "artificial intelligence", "knowledge graph", "expert system", "decision tree", "large language model",
                "интеллект", "онтологи", "экспертн", "жасанды интеллект", "жоспарлау"));

        MARKERS.put("Machine Learning", Arrays.asList(
                "learning", "neural", "transformer", "classification", "classifier", "regression",
                "clustering", "dataset", "hyperparameter", "gradient", "backpropagation", "embedding",
                "machine learning", "deep learning", "neural network", "random forest", "reinforcement learning",
                "машинное обучение", "глубокое обучение", "нейронная сеть", "нейрон", "обучен", "классификац", "машиналық оқыту"));

        MARKERS.put("Biology", Arrays.asList(
                "biology", "gene", "genome", "protein", "cell", "evolution", "organism", "dna", "rna",
                "chromosome", "enzyme", "tissue", "species", "mutation", "virus", "bacteria",
                "molecular biology", "gene expression", "genome sequencing",
                "ген", "геном", "белок", "клетк", "эволюц", "организ", "жасуша", "ДНҚ", "РНҚ"));

        MARKERS.put("Medicine", Arrays.asList(
                "medicine", "patient", "clinical", "diagnosis", "therapy", "tumor", "cancer",
                "oncology", "cardiology", "disease", "surgery", "drug", "symptom", "hospital", "vaccine", "radiology",
                "clinical trial", "health care", "public health",
                "пациент", "клиническ", "диагноз", "терапи", "опухол", "рак", "медицин", "больница", "болезн", "ауру", "емдеу"));

        MARKERS.put("Physics", Arrays.asList(
                "physics", "quantum", "photon", "particle", "relativity", "plasma", "superconductor",
                "thermodynamics", "electromagnetic", "laser", "atom", "magnetic", "optics", "gravity", "neutrino",
                "quantum mechanics", "particle physics", "quantum computing",
                "квант", "фотон", "частиц", "плазма", "атом", "физик", "магнит", "кванттық"));

        MARKERS.put("Chemistry", Arrays.asList(
                "chemistry", "chemical", "molecule", "catalyst", "catalysis", "polymer", "synthesis",
                "reaction", "compound", "acid", "spectroscopy", "solvent",
                "organic chemistry", "inorganic chemistry", "chemical reaction",
                "химия", "химическ", "молекул", "катализ", "полимер", "синтез", "реакци", "кислот"));

        MARKERS.put("Engineering", Arrays.asList(
                "engineering", "engineer", "robot", "robotics", "sensor", "turbine", "circuit",
                "actuator", "microcontroller", "mechanical", "electrical", "civil",
                "signal processing", "control system", "embedded system",
                "робот", "датчик", "инженер", "схема", "механик", "робототехника"));

        MARKERS.put("Mathematics", Arrays.asList(
                "math", "mathematics", "theorem", "proof", "manifold", "topology", "lemma",
                "equation", "algebra", "calculus", "matrix", "vector", "integral", "eigenvalue",
                "differential equation", "linear algebra", "number theory",
                "теорем", "доказательств", "алгебр", "уравнени", "математик", "вектор", "тополог", "дәлел"));

        MARKERS.put("Social Sciences", Arrays.asList(
                "sociology", "society", "social", "community", "culture", "cultural", "politics",
                "demography", "anthropology", "sovereignty", "civic",
                "social network", "social media", "political science",
                "обществ", "социальн", "культура", "политик", "социолог", "қоғам", "мәдениет"));

        MARKERS.put("Environmental Science", Arrays.asList(
                "environment", "environmental", "climate", "carbon", "emission", "sustainability",
                "ecosystem", "pollution", "ecology", "biodiversity", "solar", "deforestation",
                "climate change", "renewable energy", "global warming",
                "эколог", "климат", "выброс", "природа", "окружающая среда", "экологиялық"));

        MARKERS.put("Economics", Arrays.asList(
                "economics", "economy", "market", "inflation", "gdp", "finance", "bank",
                "pricing", "trade", "investment", "tax", "fiscal",
                "stock market", "monetary policy", "gross domestic",
                "рынок", "экономик", "инфляц", "финанс", "банк", "инвестиц", "цена", "нарық"));

        MARKERS.put("Psychology", Arrays.asList(
                "psychology", "cognition", "cognitive", "emotion", "behavior", "perception",
                "anxiety", "depression", "mental", "psychiatric", "brain", "stimulus",
                "mental health", "cognitive psychology", "behavioral study",
                "психолог", "когнитивн", "эмоц", "поведен", "психик", "мозг", "мінез"));

        MARKERS.put("Education", Arrays.asList(
                "education", "pedagogy", "student", "teacher", "school", "curriculum",
                "tutoring", "classroom", "learning", "teaching", "university", "academic",
                "higher education", "e-learning", "distance learning",
                "студент", "школа", "обучен", "педагогик", "учител", "преподавател", "университет", "білім", "мектеп"));
    }

    private HeuristicClassifier() { }

    public static Result classify(String title, String abstractText, String keywords) {
        String t = lower(title);
        String a = lower(abstractText);
        String k = lower(keywords);

        Map<String, Double> raw = new LinkedHashMap<>();
        double total = 0;
        for (String cat : AppConfig.CATEGORIES) {
            double score = 0;
            List<String> list = MARKERS.get(cat);
            if (list != null) {
                for (String m : list) {
                    score += count(t, m) * 4.0;
                    score += count(k, m) * 3.0;
                    score += count(a, m) * 1.5;
                }
            }
            raw.put(cat, score);
            total += score;
        }

        List<Map.Entry<String, Double>> sorted = new ArrayList<>(raw.entrySet());
        sorted.sort(Comparator.comparingDouble(e -> -e.getValue()));

        Map<String, Double> normalized = new LinkedHashMap<>();

        if (total <= 0) {
            double equalProb = round(1.0 / AppConfig.CATEGORIES.size());
            for (String cat : AppConfig.CATEGORIES) normalized.put(cat, equalProb);
            return new Result(AppConfig.CATEGORIES.get(0), 0.15, normalized);
        }

        String best = sorted.get(0).getKey();
        double bestScore = sorted.get(0).getValue();

        for (Map.Entry<String, Double> e : sorted) {
            normalized.put(e.getKey(), round(e.getValue() / total));
        }

        double secondScore = sorted.size() > 1 ? sorted.get(1).getValue() : 0;
        double margin = (bestScore - secondScore) / total;
        double conf = Math.min(0.98, Math.max(0.25, 0.45 + margin * 0.85));

        return new Result(best, round(conf), normalized);
    }

    private static String lower(String s) {
        return s == null ? "" : s.toLowerCase(Locale.ROOT);
    }

    private static int count(String text, String marker) {
        if (text == null || text.isEmpty() || marker == null || marker.isEmpty()) return 0;

        if (!marker.contains(" ")) {
            try {
                Pattern pattern = Pattern.compile("(?i)\\b" + Pattern.quote(marker) + "(?:s|es|ic|al|y|ies|ing|ed|tion|tions)?\\b", Pattern.UNICODE_CHARACTER_CLASS);
                Matcher matcher = pattern.matcher(text);
                int c = 0;
                while (matcher.find()) c++;
                return c;
            } catch (Exception ignored) {
                return 0;
            }
        } else {
            int c = 0, idx = 0;
            String lowerText = text.toLowerCase(Locale.ROOT);
            String lowerMarker = marker.toLowerCase(Locale.ROOT);
            while ((idx = lowerText.indexOf(lowerMarker, idx)) >= 0) {
                c++;
                idx += lowerMarker.length();
            }
            return c;
        }
    }

    private static double round(double v) {
        return Math.round(v * 10000d) / 10000d;
    }
}
