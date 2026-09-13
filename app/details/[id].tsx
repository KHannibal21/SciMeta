import { IconSymbol, type IconSymbolName } from "@/components/ui/icon-symbol";
import { Colors } from "@/constants/theme";
import { useColorScheme } from "@/hooks/use-color-scheme";
import {
  exportPublication,
  getServerMetadata,
  getServerRaw,
  reanalyzePublication,
  submitFeedback,
  updateServerMetadata,
} from "@/services/backend-api";
import {
  getPublicationById,
  savePublication,
  toggleFavorite,
  updateNotes,
} from "@/services/publication-storage";
import type {
  ExtractedEntity,
  Publication,
  Section,
} from "@/types/publication";
import {
  formatConfidence,
  getCategoryColor,
  getEntityTypeColor,
  getEntityTypeName,
  getFileIcon,
  getLanguageName,
  hasClassification,
  hasEmbedding,
  hasEntities,
  isServerSynced
} from "@/types/publication";
import * as Clipboard from "expo-clipboard";
import * as FileSystem from "expo-file-system/legacy";
import { router, useFocusEffect, useLocalSearchParams } from "expo-router";
import * as Sharing from "expo-sharing";
import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Animated,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

// ============================================================================
// ТИПТЕР
// ============================================================================

type TabName =
  | "main"
  | "abstract"
  | "ml"
  | "entities"
  | "citations"
  | "sections";

// Feedback үшін барлық мүмкін категориялар
const FEEDBACK_CATEGORIES = [
  "Computer Science",
  "Artificial Intelligence",
  "Machine Learning",
  "Biology",
  "Medicine",
  "Physics",
  "Chemistry",
  "Engineering",
  "Mathematics",
  "Social Sciences",
  "Environmental Science",
  "Economics",
  "Psychology",
  "Education",
];

// Экспорт форматтары
type ExportFormat = "json" | "xml" | "bibtex" | "dublin";

const EXPORT_FORMATS: { value: ExportFormat; label: string }[] = [
  { value: "json", label: "JSON" },
  { value: "bibtex", label: "BibTeX" },
  { value: "dublin", label: "Dublin Core" },
  { value: "xml", label: "XML" },
];

// ============================================================================
// КОМПОНЕНТ
// ============================================================================

export default function DetailsScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const colorScheme = useColorScheme();
  const colors = Colors[colorScheme ?? "light"];

  // ==========================================================================
  // STATE
  // ==========================================================================
  const [publication, setPublication] = useState<Publication | null>(null);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<TabName>("main");
  const [notesText, setNotesText] = useState("");
  const [isEditingNotes, setIsEditingNotes] = useState(false);
  const [serverSyncing, setServerSyncing] = useState(false);

  // ==========================================================================
  // АНИМАЦИЯЛАР
  // ==========================================================================
  const fadeAnim = useRef(new Animated.Value(0)).current;
  const slideAnim = useRef(new Animated.Value(30)).current;

  // ==========================================================================
  // ПУБЛИКАЦИЯНЫ ЖҮКТЕУ
  // ==========================================================================
  const loadPublication = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    try {
      const found = await getPublicationById(id);
      setPublication(found);
      if (found?.notes) setNotesText(found.notes);
    } catch (error) {
      console.error("❌ Публикацияны жүктеу қатесі:", error);
      Alert.alert("Қате", "Деректерді жүктеу кезінде қате пайда болды");
    } finally {
      setLoading(false);
    }
  }, [id]);

  // ==========================================================================
  // EFFECTS
  // ==========================================================================
  useEffect(() => {
    loadPublication();
    Animated.parallel([
      Animated.timing(fadeAnim, {
        toValue: 1,
        duration: 500,
        useNativeDriver: true,
      }),
      Animated.timing(slideAnim, {
        toValue: 0,
        duration: 500,
        useNativeDriver: true,
      }),
    ]).start();
  }, [id, fadeAnim, loadPublication, slideAnim]);

  useFocusEffect(
    useCallback(() => {
      loadPublication();
    }, [loadPublication])
  );

  // ==========================================================================
  // БАЗАЛЫҚ ӘРЕКЕТТЕР
  // ==========================================================================
  const copyToClipboard = async (text: string, label: string) => {
    try {
      await Clipboard.setStringAsync(text);
      Alert.alert("Көшірілді", `${label} буферге көшірілді`);
    } catch (error) {
      Alert.alert("Қате", "Буферге көшіру мүмкін болмады");
    }
  };

  const handleToggleFavorite = async () => {
    if (!publication) return;
    try {
      const updated = await toggleFavorite(publication.id);
      if (updated) setPublication(updated);
    } catch (error) {
      Alert.alert("Қате", "Избранное ауыстыру мүмкін болмады");
    }
  };

  const handleSaveNotes = async () => {
    if (!publication) return;
    try {
      const updated = await updateNotes(publication.id, notesText);
      if (updated) {
        setPublication(updated);
        setIsEditingNotes(false);
        Alert.alert("Сақталды", "Ескертпелер сақталды");
      }
    } catch (error) {
      Alert.alert("Қате", "Ескертпелерді сақтау мүмкін болмады");
    }
  };

  // ==========================================================================
  // СЕРВЕР ӘРЕКЕТТЕРІ
  // ==========================================================================
  const handleServerActions = () => {
    if (!publication || !isServerSynced(publication)) {
      Alert.alert("Сервер", "Бұл жарияланым серверге жіберілмеген");
      return;
    }

    Alert.alert("Сервер әрекеттері", "Таңдаңыз:", [
      {
        text: "🔄 Серверден жаңарту",
        onPress: fetchFromServer,
      },
      {
        text: "⬆️ Серверге жіберу",
        onPress: pushToServer,
      },
      {
        text: "📄 Шикі мәтінді көру",
        onPress: viewRawFromServer,
      },
      {
        text: "🔁 Қайта талдау",
        onPress: reanalyzeOnServer,
      },
      {
        text: "💬 Категорияны түзету",
        onPress: showFeedbackDialog,
      },
      { text: "Болдырмау", style: "cancel" },
    ]);
  };

  // Нормализует classification из сервера в безопасный тип Publication.classification
  const normalizeClassification = (
    c: any,
    fallback?: Publication["classification"]
  ): Publication["classification"] | undefined => {
    if (!c) return fallback;
    const rawModel = c.model_used as unknown;
    const model_used =
      rawModel === "bert" || rawModel === "tfidf" || rawModel === "none"
        ? (rawModel as "bert" | "tfidf" | "none")
        : undefined;

    return (
      {
        label: c.label,
        confidence: typeof c.confidence === "number" ? c.confidence : fallback?.confidence,
        scores: c.scores ?? fallback?.scores,
        model_used,
        user_corrected: c.user_corrected ?? fallback?.user_corrected,
      } as Publication["classification"]
    );
  };

  const fetchFromServer = async () => {
    if (!publication || !publication.serverId) return;
    setServerSyncing(true);
    try {
      const md = await getServerMetadata(publication.serverId);

      const updated: Publication = {
        ...publication,
        title: md.title ?? publication.title,
        authors: Array.isArray(md.authors)
          ? md.authors
          : typeof md.authors === "string"
          ? (md.authors as string).split(/[,;]\s*/).map((s: string) => s.trim()).filter(Boolean)
          : [...publication.authors],
        abstract: md.abstract ?? publication.abstract,
        keywords: Array.isArray(md.keywords) ? md.keywords : [...publication.keywords],
        references: Array.isArray(md.references) ? md.references : [...publication.references],
        sections: Array.isArray(md.sections) ? md.sections : [...publication.sections],
        entities: Array.isArray(md.entities) ? md.entities : [...publication.entities],
        doi: md.doi ?? publication.doi,
        language: md.language ?? publication.language,
        year: typeof md.year === "number" ? md.year : publication.year,
        category: md.classification?.label ?? publication.category,
        classification: normalizeClassification(md.classification, publication.classification),
        classificationConfidence:
          md.classification?.confidence ?? publication.classificationConfidence,
        classificationScores:
          md.classification?.scores ?? publication.classificationScores,
        embedding: md.embedding ?? publication.embedding,
        summary: md.summary ?? publication.summary,
        domain: md.domain ?? publication.domain,
        status: (md.status as any) ?? publication.status,
        journal: md.journal ?? publication.journal,
        mlVersion: md.ml_version ?? publication.mlVersion,
        citationsCount: md.num_references ?? publication.citationsCount,
        _confidence: md._confidence,
        _methods: md._methods,
        updatedAt: new Date().toISOString(),
      };

      await savePublication(updated);
      setPublication(updated);
      Alert.alert("✅ Сәтті", "Метадеректер серверден жаңартылды");
    } catch (e: any) {
      Alert.alert("❌ Сервер қатесі", e?.message || "Жаңарту мүмкін болмады");
    } finally {
      setServerSyncing(false);
    }
  };

  const pushToServer = async () => {
    if (!publication || !publication.serverId) return;
    setServerSyncing(true);
    try {
      const updates = {
        title: publication.title,
        authors: [...publication.authors],
        abstract: publication.abstract,
        keywords: [...publication.keywords],
        doi: publication.doi,
        year: publication.year,
      };

      const md = await updateServerMetadata(publication.serverId, updates);

      const updated: Publication = {
        ...publication,
        title: md.title ?? publication.title,
        authors: Array.isArray(md.authors) ? md.authors : [...publication.authors],
        abstract: md.abstract ?? publication.abstract,
        keywords: Array.isArray(md.keywords) ? md.keywords : [...publication.keywords],
        doi: md.doi ?? publication.doi,
        year: typeof md.year === "number" ? md.year : publication.year,
        category: md.classification?.label ?? publication.category,
        classificationConfidence:
          md.classification?.confidence ?? publication.classificationConfidence,
        updatedAt: new Date().toISOString(),
      };

      await savePublication(updated);
      setPublication(updated);
      Alert.alert("✅ Сәтті", "Өзгерістер серверге жіберілді");
    } catch (e: any) {
      Alert.alert("❌ Сервер қатесі", e?.message || "Синхрондау мүмкін болмады");
    } finally {
      setServerSyncing(false);
    }
  };

  const viewRawFromServer = async () => {
    if (!publication || !publication.serverId) return;
    setServerSyncing(true);
    try {
      const text = await getServerRaw(publication.serverId);
      if (text && text.length > 0) {
        await Clipboard.setStringAsync(text);
        Alert.alert(
          "📄 Шикі мәтін",
          `Мәтін буферге көшірілді (${text.length} таңба).\n\nБасқа қосымшаға қойып көріңіз.`,
          [
            { text: "OK" },
            {
              text: "Бөлісу",
              onPress: async () => {
                try {
                  const fileUri =
                    FileSystem.documentDirectory + `raw_${publication.id}.txt`;
                  await FileSystem.writeAsStringAsync(fileUri, text);
                  if (await Sharing.isAvailableAsync()) {
                    await Sharing.shareAsync(fileUri);
                  }
                } catch (error) {
                  Alert.alert("Қате", "Файлды бөлісу мүмкін болмады");
                }
              },
            },
          ]
        );
      } else {
        Alert.alert("⚠️ Шикі мәтін жоқ", "Серверде шикі мәтін табылмады");
      }
    } catch (e: any) {
      Alert.alert("❌ Қате", e?.message || "Шикі мәтінді алу мүмкін болмады");
    } finally {
      setServerSyncing(false);
    }
  };

  const reanalyzeOnServer = async () => {
    if (!publication || !publication.serverId) return;

    Alert.alert(
      "Қайта талдау",
      "Публикация серверде қайта талданады. Бұл 30-60 секунд алуы мүмкін. Жалғастырасыз ба?",
      [
        { text: "Болдырмау", style: "cancel" },
        {
          text: "Қайта талдау",
          onPress: async () => {
            setServerSyncing(true);
            try {
              const md = await reanalyzePublication(publication.serverId!);

              const updated: Publication = {
                ...publication,
                title: md.title ?? publication.title,
                authors: Array.isArray(md.authors) ? md.authors : [...publication.authors],
                abstract: md.abstract ?? publication.abstract,
                keywords: Array.isArray(md.keywords) ? md.keywords : [...publication.keywords],
                references: Array.isArray(md.references) ? md.references : [...publication.references],
                sections: Array.isArray(md.sections) ? md.sections : [...publication.sections],
                entities: Array.isArray(md.entities) ? md.entities : [...publication.entities],
                category: md.classification?.label ?? publication.category,
                classification: normalizeClassification(md.classification, publication.classification),
                classificationConfidence:
                  md.classification?.confidence ?? publication.classificationConfidence,
                classificationScores:
                  md.classification?.scores ?? publication.classificationScores,
                embedding: md.embedding ?? publication.embedding,
                summary: md.summary ?? publication.summary,
                domain: md.domain ?? publication.domain,
                citationsCount: md.num_references ?? publication.citationsCount,
                mlVersion: md.ml_version ?? publication.mlVersion,
                _confidence: md._confidence,
                _methods: md._methods,
                updatedAt: new Date().toISOString(),
              };

              await savePublication(updated);
              setPublication(updated);

              Alert.alert(
                "✅ Қайта талданды",
                `Жаңа категория: ${md.classification?.label ?? "unknown"}\n` +
                  `Сенімділік: ${formatConfidence(md.classification?.confidence)}`
              );
            } catch (e: any) {
              Alert.alert("❌ Қате", e?.message || "Қайта талдау мүмкін болмады");
            } finally {
              setServerSyncing(false);
            }
          },
        },
      ]
    );
  };

  const showFeedbackDialog = () => {
    if (!publication) return;

    // Alert.alert тек 3 опцияны қолдайды, сондықтан категорияларды топтастырамыз
    Alert.alert(
      "💬 Категорияны түзету",
      "Модельді қайта оқыту үшін дұрыс категорияны көрсетіңіз:",
      [
        {
          text: "CS / AI / ML",
          onPress: () => showCategorySubmenu(["Computer Science", "Artificial Intelligence", "Machine Learning"]),
        },
        {
          text: "Физика / Математика / Инженерия",
          onPress: () => showCategorySubmenu(["Physics", "Mathematics", "Engineering"]),
        },
        {
          text: "Биология / Медицина / Химия",
          onPress: () => showCategorySubmenu(["Biology", "Medicine", "Chemistry"]),
        },
      ]
    );
  };

  const showCategorySubmenu = (categories: string[]) => {
    const buttons: any[] = categories.map((cat) => ({
      text: cat,
      onPress: () => submitFeedbackToServer(cat),
    }));
    buttons.push({ text: "Болдырмау", style: "cancel" });

    Alert.alert("Категорияны таңдаңыз", "Нақты категорияны таңдаңыз:", buttons);
  };

  const submitFeedbackToServer = async (correctedLabel: string) => {
    if (!publication || !publication.serverId) return;
    try {
      await submitFeedback({
        publication_id: publication.serverId,
        corrected_label: correctedLabel,
      });

      // Локальды жаңарту
      const updated: Publication = {
        ...publication,
        category: correctedLabel,
        classification: publication.classification
          ? {
              ...publication.classification,
              label: correctedLabel,
              user_corrected: true,
            }
          : {
              label: correctedLabel,
              user_corrected: true,
            },
        updatedAt: new Date().toISOString(),
      };

      await savePublication(updated);
      setPublication(updated);

      Alert.alert(
        "✅ Түзету сақталды",
        `Категория "${correctedLabel}" ретінде белгіленді.\n` +
          `Модель келесі қайта оқытуда жақсарады.`
      );
    } catch (e: any) {
      Alert.alert("❌ Қате", e?.message || "Түзетуді сақтау мүмкін болмады");
    }
  };

  // ==========================================================================
  // ЭКСПОРТ
  // ==========================================================================
  const handleExport = () => {
    if (!publication) return;

    Alert.alert("📤 Экспорт", "Форматты таңдаңыз:", [
      { text: "JSON", onPress: () => exportAs("json") },
      { text: "BibTeX", onPress: () => exportAs("bibtex") },
      { text: "Dublin Core", onPress: () => exportAs("dublin") },
      { text: "XML", onPress: () => exportAs("xml") },
      { text: "Болдырмау", style: "cancel" },
    ]);
  };

  const exportAs = async (format: ExportFormat) => {
    if (!publication) return;

    try {
      let content: string;
      let extension: string;
      let mimeType: string;

      // Сервер қолжетімді болса және синхрондалған болса — серверден экспорт
      if (isServerSynced(publication)) {
        try {
          const data = await exportPublication(publication.serverId!, format);
          content = typeof data === "string" ? data : JSON.stringify(data, null, 2);
        } catch (error) {
          // Fallback: локальды экспорт
          console.warn("⚠️  Сервер экспорты сәтсіз, локальды қолданылады");
          content = localExport(publication, format);
        }
      } else {
        content = localExport(publication, format);
      }

      // Кеңейтім және MIME тип
      switch (format) {
        case "json":
          extension = "json";
          mimeType = "application/json";
          break;
        case "bibtex":
          extension = "bib";
          mimeType = "text/plain";
          break;
        case "dublin":
        case "xml":
          extension = "xml";
          mimeType = "application/xml";
          break;
        default:
          extension = "txt";
          mimeType = "text/plain";
      }

      // Файлды сақтау
      const fileUri =
        FileSystem.documentDirectory +
        `scimeta_${publication.id}.${extension}`;
      await FileSystem.writeAsStringAsync(fileUri, content);

      // Бөлісу
      if (await Sharing.isAvailableAsync()) {
        await Sharing.shareAsync(fileUri, {
          mimeType,
          dialogTitle: `${format.toUpperCase()} экспорты`,
        });
      } else {
        await Clipboard.setStringAsync(content);
        Alert.alert(
          "📋 Көшірілді",
          `${format.toUpperCase()} буферге көшірілді`
        );
      }
    } catch (error) {
      Alert.alert("❌ Қате", "Экспорт мүмкін болмады");
    }
  };

  const localExport = (pub: Publication, format: ExportFormat): string => {
    switch (format) {
      case "json": {
        const { embedding, ...data } = pub;
        return JSON.stringify(data, null, 2);
      }
      case "bibtex": {
        const authors = pub.authors.join(" and ");
        const key =
          (pub.authors[0]?.split(" ").pop() || "anon") + (pub.year || "");
        return `@article{${key},
  title = {${pub.title}},
  author = {${authors}},
  year = {${pub.year || ""}},
  doi = {${pub.doi || ""}},
  keywords = {${pub.keywords.join(", ")}},
  abstract = {${(pub.abstract || "").slice(0, 500)}},
  category = {${pub.category || ""}}
}`;
      }
      case "dublin": {
        return `<?xml version="1.0" encoding="UTF-8"?>
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
  <dc:title>${escapeXml(pub.title)}</dc:title>
  ${pub.authors
    .map((a) => `<dc:creator>${escapeXml(a)}</dc:creator>`)
    .join("\n  ")}
  <dc:date>${pub.year || ""}</dc:date>
  <dc:identifier>${pub.doi || ""}</dc:identifier>
  <dc:language>${pub.language || "unknown"}</dc:language>
  <dc:description>${escapeXml(pub.abstract || "")}</dc:description>
  <dc:subject>${escapeXml(pub.keywords.join(", "))}</dc:subject>
  <dc:type>${escapeXml(pub.category || "")}</dc:type>
</metadata>`;
      }
      case "xml": {
        return `<?xml version="1.0" encoding="UTF-8"?>
<publication>
  <title>${escapeXml(pub.title)}</title>
  <authors>${escapeXml(pub.authors.join(", "))}</authors>
  <year>${pub.year || ""}</year>
  <doi>${escapeXml(pub.doi || "")}</doi>
  <language>${pub.language || ""}</language>
  <abstract>${escapeXml(pub.abstract || "")}</abstract>
  <keywords>${escapeXml(pub.keywords.join(", "))}</keywords>
  <category>${escapeXml(pub.category || "")}</category>
  <confidence>${pub.classificationConfidence || 0}</confidence>
</publication>`;
      }
    }
  };

  const escapeXml = (str: string): string => {
    if (!str) return "";
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&apos;");
  };

  // ==========================================================================
  // TABS RENDER
  // ==========================================================================
  const renderTabs = () => {
    if (!publication) return null;

    const tabs: {
      id: TabName;
      label: string;
      show: boolean;
      icon: IconSymbolName;
    }[] = [
      { id: "main", label: "Негізгі", show: true, icon: "doc.text.fill" },
      {
        id: "abstract",
        label: "Аннотация",
        show: true,
        icon: "text.alignleft",
      },
      {
        id: "ml",
        label: "ML",
        show: hasClassification(publication),
        icon: "server.rack",
      },
      {
        id: "entities",
        label: "NER",
        show: hasEntities(publication),
        icon: "person.text.rectangle",
      },
      {
        id: "citations",
        label: "Дәйексөз",
        show: true,
        icon: "quote.opening",
      },
      {
        id: "sections",
        label: "Бөлімдер",
        show: publication.sections.length > 0,
        icon: "list.bullet",
      },
    ];

    return (
      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={styles.tabsContainer}
      >
        {tabs
          .filter((t) => t.show)
          .map((tab) => (
            <TouchableOpacity
              key={tab.id}
              style={[
                styles.tab,
                activeTab === tab.id && {
                  borderBottomColor: colors.tint,
                  borderBottomWidth: 2,
                },
              ]}
              onPress={() => setActiveTab(tab.id)}
            >
              <IconSymbol
                name={tab.icon}
                size={14}
                color={activeTab === tab.id ? colors.tint : colors.icon}
              />
              <Text
                style={[
                  styles.tabText,
                  { color: activeTab === tab.id ? colors.tint : colors.icon },
                ]}
              >
                {tab.label}
              </Text>
            </TouchableOpacity>
          ))}
      </ScrollView>
    );
  };

  // ==========================================================================
  // ӨРІСТІ РЕНДЕРЛЕУ
  // ==========================================================================
  const renderField = (
    iconName: IconSymbolName,
    label: string,
    value: string | undefined,
    copyValue?: string,
    confidence?: number
  ) => {
    if (!value) return null;
    const textToCopy = copyValue ?? value;
    return (
      <View style={styles.field}>
        <IconSymbol name={iconName} size={20} color={colors.icon} />
        <View style={styles.fieldContent}>
          <View style={styles.fieldHeader}>
            <Text style={[styles.fieldLabel, { color: colors.icon }]}>
              {label}
            </Text>
            {confidence !== undefined && confidence > 0 && (
              <View
                style={[
                  styles.confidenceBadge,
                  {
                    backgroundColor:
                      confidence >= 0.8
                        ? "#10B98120"
                        : confidence >= 0.6
                        ? "#F59E0B20"
                        : colors.icon + "20",
                  },
                ]}
              >
                <Text
                  style={[
                    styles.confidenceText,
                    {
                      color:
                        confidence >= 0.8
                          ? "#10B981"
                          : confidence >= 0.6
                          ? "#F59E0B"
                          : colors.icon,
                    },
                  ]}
                >
                  {formatConfidence(confidence)}
                </Text>
              </View>
            )}
          </View>
          <Text
            style={[styles.fieldValue, { color: colors.text }]}
            numberOfLines={5}
          >
            {value}
          </Text>
        </View>
        {textToCopy && (
          <TouchableOpacity
            onPress={() => copyToClipboard(textToCopy, label)}
            style={styles.copyButton}
          >
            <IconSymbol name="doc.on.doc" size={18} color={colors.icon} />
          </TouchableOpacity>
        )}
      </View>
    );
  };

  // ==========================================================================
  // КОНТЕНТ РЕНДЕРЛЕУ
  // ==========================================================================
  const renderContent = () => {
    if (!publication) return null;

    switch (activeTab) {
      // --------------------------------------------------------------------
      // НЕГІЗГІ
      // --------------------------------------------------------------------
      case "main":
        return (
          <View
            style={[
              styles.contentCard,
              {
                backgroundColor: colors.cardBackground,
                borderColor: colors.border,
              },
            ]}
          >
            {/* КАТЕГОРИЯ БЕЙДЖІ */}
            {publication.category && (
              <View style={styles.categoryHeader}>
                <View
                  style={[
                    styles.categoryBadgeLarge,
                    {
                      backgroundColor:
                        getCategoryColor(publication.category) + "20",
                    },
                  ]}
                >
                  <IconSymbol
                    name="tag.fill"
                    size={14}
                    color={getCategoryColor(publication.category)}
                  />
                  <Text
                    style={[
                      styles.categoryBadgeLargeText,
                      { color: getCategoryColor(publication.category) },
                    ]}
                    numberOfLines={1}
                  >
                    {publication.category}
                  </Text>
                  {publication.classificationConfidence && (
                    <Text
                      style={[
                        styles.categoryConfidence,
                        { color: getCategoryColor(publication.category) },
                      ]}
                    >
                      {formatConfidence(publication.classificationConfidence)}
                    </Text>
                  )}
                </View>
                {publication.domain && (
                  <Text style={[styles.domainText, { color: colors.icon }]}>
                    {publication.domain}
                  </Text>
                )}
              </View>
            )}

            {renderField(
              "doc.text.fill",
              "Тақырып",
              publication.title,
              undefined,
              publication._confidence?.title
            )}
            {renderField(
              "person.fill",
              "Авторлар",
              publication.authors.join(", "),
              undefined,
              publication._confidence?.authors
            )}
            {renderField(
              "calendar",
              "Жыл",
              publication.year?.toString(),
              undefined,
              publication._confidence?.year
            )}
            {renderField(
              "link",
              "DOI",
              publication.doi,
              publication.doi,
              publication._confidence?.doi
            )}
            {renderField("book.fill", "Журнал", publication.journal)}
            {renderField(
              "globe",
              "Тіл",
              publication.language
                ? getLanguageName(publication.language)
                : undefined,
              publication.language,
              publication._confidence?.language
            )}

            {/* КІЛТ СӨЗДЕР */}
            {publication.keywords.length > 0 && (
              <View style={styles.field}>
                <IconSymbol name="tag.fill" size={20} color={colors.icon} />
                <View style={styles.fieldContent}>
                  <Text style={[styles.fieldLabel, { color: colors.icon }]}>
                    Кілт сөздер
                  </Text>
                  <View style={styles.keywordContainer}>
                    {publication.keywords.map((kw, idx) => (
                      <TouchableOpacity
                        key={idx}
                        style={[
                          styles.keyword,
                          { backgroundColor: colors.tint + "20" },
                        ]}
                        onPress={() => copyToClipboard(kw, "Кілт сөз")}
                      >
                        <Text
                          style={[styles.keywordText, { color: colors.tint }]}
                        >
                          {kw}
                        </Text>
                      </TouchableOpacity>
                    ))}
                  </View>
                </View>
              </View>
            )}

            {/* ЕСКЕРТПЕЛЕР */}
            <View style={styles.notesSection}>
              <View style={styles.notesHeader}>
                <IconSymbol name="note.text" size={18} color={colors.icon} />
                <Text style={[styles.notesTitle, { color: colors.icon }]}>
                  Ескертпелер
                </Text>
                {!isEditingNotes && (
                  <TouchableOpacity onPress={() => setIsEditingNotes(true)}>
                    <IconSymbol name="pencil" size={16} color={colors.tint} />
                  </TouchableOpacity>
                )}
              </View>
              {isEditingNotes ? (
                <View>
                  <TextInput
                    style={[
                      styles.notesInput,
                      { color: colors.text, borderColor: colors.border },
                    ]}
                    value={notesText}
                    onChangeText={setNotesText}
                    placeholder="Ескертпе қосыңыз..."
                    placeholderTextColor={colors.icon}
                    multiline
                    numberOfLines={4}
                  />
                  <View style={styles.notesActions}>
                    <TouchableOpacity
                      style={[
                        styles.notesActionBtn,
                        { borderColor: colors.border },
                      ]}
                      onPress={() => {
                        setIsEditingNotes(false);
                        setNotesText(publication.notes || "");
                      }}
                    >
                      <Text
                        style={[
                          styles.notesActionText,
                          { color: colors.icon },
                        ]}
                      >
                        Болдырмау
                      </Text>
                    </TouchableOpacity>
                    <TouchableOpacity
                      style={[
                        styles.notesActionBtn,
                        { backgroundColor: colors.tint },
                      ]}
                      onPress={handleSaveNotes}
                    >
                      <Text
                        style={[styles.notesActionText, { color: "#fff" }]}
                      >
                        Сақтау
                      </Text>
                    </TouchableOpacity>
                  </View>
                </View>
              ) : (
                <Text
                  style={[styles.notesText, { color: colors.text }]}
                  onPress={() => setIsEditingNotes(true)}
                >
                  {publication.notes ||
                    "Ескертпе жоқ. Қосу үшін басыңыз."}
                </Text>
              )}
            </View>
          </View>
        );

      // --------------------------------------------------------------------
      // АННОТАЦИЯ
      // --------------------------------------------------------------------
      case "abstract":
        return (
          <View
            style={[
              styles.contentCard,
              {
                backgroundColor: colors.cardBackground,
                borderColor: colors.border,
              },
            ]}
          >
            {/* SUMMARY (AI генерацияланған) */}
            {publication.summary && (
              <View style={styles.summaryBox}>
                <View style={styles.summaryHeader}>
                  <IconSymbol name="sparkles" size={16} color={colors.tint} />
                  <Text style={[styles.summaryTitle, { color: colors.tint }]}>
                    AI Саммари
                  </Text>
                </View>
                <Text style={[styles.summaryText, { color: colors.text }]}>
                  {publication.summary}
                </Text>
              </View>
            )}

            <View style={styles.field}>
              <IconSymbol name="doc.text.fill" size={20} color={colors.icon} />
              <View style={styles.fieldContent}>
                <Text style={[styles.fieldLabel, { color: colors.icon }]}>
                  Аннотация
                </Text>
                <Text style={[styles.abstractText, { color: colors.text }]}>
                  {publication.abstract || "Аннотация жоқ"}
                </Text>
              </View>
              {publication.abstract && (
                <TouchableOpacity
                  onPress={() =>
                    copyToClipboard(publication.abstract || "", "Аннотация")
                  }
                  style={styles.copyButton}
                >
                  <IconSymbol
                    name="doc.on.doc"
                    size={18}
                    color={colors.icon}
                  />
                </TouchableOpacity>
              )}
            </View>
          </View>
        );

      // --------------------------------------------------------------------
      // ML ҚОЙЫНДЫСЫ
      // --------------------------------------------------------------------
      case "ml":
        return (
          <View
            style={[
              styles.contentCard,
              {
                backgroundColor: colors.cardBackground,
                borderColor: colors.border,
              },
            ]}
          >
            <View style={styles.mlSectionHeader}>
              <IconSymbol name="server.rack" size={22} color={colors.tint} />
              <Text style={[styles.mlSectionTitle, { color: colors.text }]}>
                ML Талдау нәтижелері
              </Text>
            </View>

            {/* Классификация */}
            {publication.category && (
              <View style={styles.mlBlock}>
                <Text style={[styles.mlBlockTitle, { color: colors.icon }]}>
                  САНАТ (CLASSIFICATION)
                </Text>
                <View
                  style={[
                    styles.mlCategoryCard,
                    {
                      backgroundColor:
                        getCategoryColor(publication.category) + "15",
                      borderColor:
                        getCategoryColor(publication.category) + "40",
                    },
                  ]}
                >
                  <View style={styles.mlCategoryTop}>
                    <Text
                      style={[
                        styles.mlCategoryName,
                        { color: getCategoryColor(publication.category) },
                      ]}
                    >
                      {publication.category}
                    </Text>
                    {publication.classificationConfidence && (
                      <Text
                        style={[
                          styles.mlConfidenceLarge,
                          { color: getCategoryColor(publication.category) },
                        ]}
                      >
                        {formatConfidence(publication.classificationConfidence)}
                      </Text>
                    )}
                  </View>
                  {publication.classificationConfidence && (
                    <View
                      style={[
                        styles.confidenceBar,
                        { backgroundColor: colors.border },
                      ]}
                    >
                      <View
                        style={[
                          styles.confidenceBarFill,
                          {
                            backgroundColor: getCategoryColor(
                              publication.category
                            ),
                            width: `${publication.classificationConfidence * 100}%`,
                          },
                        ]}
                      />
                    </View>
                  )}
                </View>
              </View>
            )}

            {/* Домен */}
            {publication.domain && (
              <View style={styles.mlBlock}>
                <Text style={[styles.mlBlockTitle, { color: colors.icon }]}>
                  ДОМЕН
                </Text>
                <Text
                  style={[styles.mlDomainValue, { color: colors.text }]}
                >
                  {publication.domain}
                </Text>
              </View>
            )}

            {/* Барлық Scores */}
            {publication.classificationScores &&
              Object.keys(publication.classificationScores).length > 0 && (
                <View style={styles.mlBlock}>
                  <Text
                    style={[styles.mlBlockTitle, { color: colors.icon }]}
                  >
                    БАРЛЫҚ БАҒАЛАР
                  </Text>
                  {Object.entries(publication.classificationScores)
                    .sort(([, a], [, b]) => b - a)
                    .slice(0, 6)
                    .map(([cat, score]) => (
                      <View key={cat} style={styles.scoreRow}>
                        <Text
                          style={[styles.scoreLabel, { color: colors.text }]}
                          numberOfLines={1}
                        >
                          {cat}
                        </Text>
                        <View
                          style={[
                            styles.scoreBarContainer,
                            { backgroundColor: colors.border },
                          ]}
                        >
                          <View
                            style={[
                              styles.scoreBarFill,
                              {
                                backgroundColor: getCategoryColor(cat),
                                width: `${Math.round(score * 100)}%`,
                              },
                            ]}
                          />
                        </View>
                        <Text
                          style={[styles.scoreValue, { color: colors.icon }]}
                        >
                          {Math.round(score * 100)}%
                        </Text>
                      </View>
                    ))}
                </View>
              )}

            {/* Эмбеддинг ақпараты */}
            {hasEmbedding(publication) && publication.embedding && (
              <View style={styles.mlBlock}>
                <Text
                  style={[styles.mlBlockTitle, { color: colors.icon }]}
                >
                  ЭМБЕДДИНГ
                </Text>
                <View
                  style={[
                    styles.embeddingInfo,
                    {
                      backgroundColor: colors.tint + "10",
                      borderColor: colors.border,
                    },
                  ]}
                >
                  <IconSymbol
                    name="chart.bar.fill"
                    size={18}
                    color={colors.tint}
                  />
                  <Text
                    style={[styles.embeddingText, { color: colors.text }]}
                  >
                    {publication.embedding.length} өлшем
                  </Text>
                  <Text
                    style={[
                      styles.embeddingSubtext,
                      { color: colors.icon },
                    ]}
                  >
                    Семантикалық іздеу үшін
                  </Text>
                </View>
              </View>
            )}

            {/* ML Версиясы */}
            {publication.mlVersion && (
              <View style={styles.mlBlock}>
                <Text
                  style={[styles.mlBlockTitle, { color: colors.icon }]}
                >
                  МОДЕЛЬ НҰСҚАСЫ
                </Text>
                <View
                  style={[
                    styles.versionBadge,
                    { backgroundColor: colors.tint + "15" },
                  ]}
                >
                  <IconSymbol
                    name="server.rack"
                    size={14}
                    color={colors.tint}
                  />
                  <Text
                    style={[styles.versionText, { color: colors.tint }]}
                  >
                    SciMeta Server {publication.mlVersion}
                  </Text>
                </View>
              </View>
            )}

            {/* Сервер ID */}
            {publication.serverId && (
              <View style={styles.mlBlock}>
                <Text
                  style={[styles.mlBlockTitle, { color: colors.icon }]}
                >
                  СЕРВЕР ID
                </Text>
                <TouchableOpacity
                  onPress={() =>
                    copyToClipboard(
                      String(publication.serverId),
                      "Сервер ID"
                    )
                  }
                  style={[
                    styles.serverIdBox,
                    { backgroundColor: colors.border + "30" },
                  ]}
                >
                  <Text
                    style={[styles.serverIdText, { color: colors.text }]}
                  >
                    #{publication.serverId}
                  </Text>
                  <IconSymbol
                    name="doc.on.doc"
                    size={14}
                    color={colors.icon}
                  />
                </TouchableOpacity>
              </View>
            )}

            {/* Feedback батырмасы */}
            {isServerSynced(publication) && (
              <TouchableOpacity
                style={[
                  styles.feedbackButton,
                  {
                    backgroundColor: colors.tint + "15",
                    borderColor: colors.tint + "40",
                  },
                ]}
                onPress={showFeedbackDialog}
              >
                <IconSymbol name="pencil" size={16} color={colors.tint} />
                <Text
                  style={[
                    styles.feedbackButtonText,
                    { color: colors.tint },
                  ]}
                >
                  Категория дұрыс емес пе? Түзету жіберу
                </Text>
              </TouchableOpacity>
            )}
          </View>
        );

      // --------------------------------------------------------------------
      // NER НЫСАНДАР
      // --------------------------------------------------------------------
      case "entities":
        const entities = publication.entities;
        const entitiesByType: Record<string, ExtractedEntity[]> = {};
        entities.forEach((e) => {
          if (!entitiesByType[e.type]) entitiesByType[e.type] = [];
          entitiesByType[e.type].push(e);
        });

        return (
          <View
            style={[
              styles.contentCard,
              {
                backgroundColor: colors.cardBackground,
                borderColor: colors.border,
              },
            ]}
          >
            <View style={styles.mlSectionHeader}>
              <IconSymbol
                name="person.text.rectangle"
                size={22}
                color={colors.tint}
              />
              <Text style={[styles.mlSectionTitle, { color: colors.text }]}>
                NER: Атаулы нысандар
              </Text>
            </View>

            <Text style={[styles.entitiesSubtitle, { color: colors.icon }]}>
              Табылған: {entities.length} нысан
            </Text>

            {Object.entries(entitiesByType).map(([type, items]) => (
              <View key={type} style={styles.entitiesGroup}>
                <View style={styles.entitiesGroupHeader}>
                  <View
                    style={[
                      styles.entityTypeBadge,
                      { backgroundColor: getEntityTypeColor(type) + "20" },
                    ]}
                  >
                    <Text
                      style={[
                        styles.entityTypeText,
                        { color: getEntityTypeColor(type) },
                      ]}
                    >
                      {getEntityTypeName(type)}
                    </Text>
                  </View>
                  <Text
                    style={[styles.entityCount, { color: colors.icon }]}
                  >
                    {items.length}
                  </Text>
                </View>
                <View style={styles.entitiesList}>
                  {items.map((entity, idx) => (
                    <TouchableOpacity
                      key={idx}
                      style={[
                        styles.entityItem,
                        { borderColor: colors.border },
                      ]}
                      onPress={() =>
                        copyToClipboard(
                          entity.text,
                          getEntityTypeName(entity.type)
                        )
                      }
                    >
                      <View
                        style={[
                          styles.entityDot,
                          {
                            backgroundColor: getEntityTypeColor(entity.type),
                          },
                        ]}
                      />
                      <Text
                        style={[
                          styles.entityText,
                          { color: colors.text },
                        ]}
                        numberOfLines={2}
                      >
                        {entity.text}
                      </Text>
                      {entity.score !== undefined && (
                        <Text
                          style={[
                            styles.entityScore,
                            { color: colors.icon },
                          ]}
                        >
                          {Math.round(entity.score * 100)}%
                        </Text>
                      )}
                    </TouchableOpacity>
                  ))}
                </View>
              </View>
            ))}
          </View>
        );

      // --------------------------------------------------------------------
      // ДӘЙЕКСӨЗДЕР
      // --------------------------------------------------------------------
      case "citations":
        return (
          <View
            style={[
              styles.contentCard,
              {
                backgroundColor: colors.cardBackground,
                borderColor: colors.border,
              },
            ]}
          >
            <View style={styles.field}>
              <IconSymbol
                name="quote.opening"
                size={20}
                color={colors.icon}
              />
              <View style={styles.fieldContent}>
                <Text style={[styles.fieldLabel, { color: colors.icon }]}>
                  Дәйексөздер саны
                </Text>
                <Text style={[styles.fieldValue, { color: colors.text }]}>
                  {publication.citationsCount || 0}
                </Text>
              </View>
            </View>

            {publication.references.length > 0 && (
              <View style={styles.referencesContainer}>
                <Text
                  style={[
                    styles.referencesTitle,
                    { color: colors.text },
                  ]}
                >
                  Әдебиеттер тізімі ({publication.references.length}):
                </Text>
                {publication.references.map((ref, idx) => (
                  <TouchableOpacity
                    key={idx}
                    style={[
                      styles.referenceItem,
                      { borderColor: colors.border },
                    ]}
                    onPress={() => copyToClipboard(ref, "Дереккөз")}
                  >
                    <Text
                      style={[
                        styles.referenceIdx,
                        { color: colors.tint },
                      ]}
                    >
                      [{idx + 1}]
                    </Text>
                    <Text
                      style={[
                        styles.referenceText,
                        { color: colors.icon },
                      ]}
                    >
                      {ref}
                    </Text>
                  </TouchableOpacity>
                ))}
              </View>
            )}

            {publication.references.length === 0 && (
              <View style={styles.emptyState}>
                <IconSymbol
                  name="doc.text.magnifyingglass"
                  size={32}
                  color={colors.icon}
                />
                <Text
                  style={[styles.emptyStateText, { color: colors.icon }]}
                >
                  Әдебиеттер тізімі табылмады
                </Text>
              </View>
            )}
          </View>
        );

      // --------------------------------------------------------------------
      // БӨЛІМДЕР
      // --------------------------------------------------------------------
      case "sections":
        return (
          <View
            style={[
              styles.contentCard,
              {
                backgroundColor: colors.cardBackground,
                borderColor: colors.border,
              },
            ]}
          >
            {publication.sections.map((section: Section, idx: number) => (
              <View key={idx} style={styles.sectionContainer}>
                <Text
                  style={[styles.sectionTitle, { color: colors.text }]}
                >
                  {section.number && `${section.number}. `}
                  {section.title}
                </Text>
                {section.content && (
                  <Text
                    style={[
                      styles.sectionContent,
                      { color: colors.icon },
                    ]}
                  >
                    {section.content}
                  </Text>
                )}
              </View>
            ))}
          </View>
        );

      default:
        return null;
    }
  };

  // ==========================================================================
  // ЖҮКТЕЛУ / БОС КҮЙ
  // ==========================================================================
  if (loading) {
    return (
      <View
        style={[
          styles.centerContainer,
          { backgroundColor: colors.background },
        ]}
      >
        <ActivityIndicator size="large" color={colors.tint} />
        <Text style={[styles.loadingText, { color: colors.icon }]}>
          Жүктелуде...
        </Text>
      </View>
    );
  }

  if (!publication) {
    return (
      <View
        style={[
          styles.centerContainer,
          { backgroundColor: colors.background },
        ]}
      >
        <IconSymbol
          name="exclamationmark.triangle.fill"
          size={60}
          color={colors.icon}
        />
        <Text style={[styles.errorText, { color: colors.text }]}>
          Жарияланым табылмады
        </Text>
        <TouchableOpacity
          style={[styles.backButton, { backgroundColor: colors.tint }]}
          onPress={() => router.back()}
        >
          <Text style={styles.backButtonText}>Артқа</Text>
        </TouchableOpacity>
      </View>
    );
  }

  // ==========================================================================
  // НЕГІЗГІ RENDER
  // ==========================================================================
  return (
    <SafeAreaView
      style={{ flex: 1, backgroundColor: colors.background }}
      edges={["top", "left", "right", "bottom"]}
    >
      <View style={[styles.container, { backgroundColor: colors.background }]}>
        {/* HEADER */}
        <Animated.View
          style={[
            styles.header,
            { opacity: fadeAnim, transform: [{ translateY: slideAnim }] },
          ]}
        >
          <TouchableOpacity
            onPress={() => router.back()}
            style={styles.backIcon}
          >
            <IconSymbol
              name="chevron.left"
              size={28}
              color={colors.tint}
            />
          </TouchableOpacity>

          <View style={styles.headerCenter}>
            <IconSymbol
              name={getFileIcon(publication.fileType) as IconSymbolName}
              size={22}
              color={colors.tint}
            />
            <Text
              style={[styles.headerTitle, { color: colors.text }]}
              numberOfLines={1}
            >
              {publication.title}
            </Text>
          </View>

          <TouchableOpacity
            onPress={handleToggleFavorite}
            style={styles.headerButton}
          >
            <IconSymbol
              name={publication.isFavorite ? "star.fill" : "star"}
              size={24}
              color={publication.isFavorite ? "#F59E0B" : colors.icon}
            />
          </TouchableOpacity>

          {isServerSynced(publication) && (
            <TouchableOpacity
              onPress={handleServerActions}
              style={styles.headerButton}
              disabled={serverSyncing}
            >
              {serverSyncing ? (
                <ActivityIndicator size="small" color={colors.tint} />
              ) : (
                <IconSymbol
                  name="cloud.fill"
                  size={22}
                  color={colors.tint}
                />
              )}
            </TouchableOpacity>
          )}

          <TouchableOpacity
            onPress={handleExport}
            style={styles.headerButton}
          >
            <IconSymbol
              name="square.and.arrow.up"
              size={22}
              color={colors.tint}
            />
          </TouchableOpacity>
        </Animated.View>

        {/* TABS */}
        <Animated.View style={{ opacity: fadeAnim }}>
          {renderTabs()}
        </Animated.View>

        {/* CONTENT */}
        <Animated.ScrollView
          style={[styles.scrollView, { opacity: fadeAnim }]}
          contentContainerStyle={styles.scrollContent}
          showsVerticalScrollIndicator={false}
        >
          {renderContent()}
        </Animated.ScrollView>
      </View>
    </SafeAreaView>
  );
}

// ============================================================================
// СТИЛЬДЕР
// ============================================================================

const styles = StyleSheet.create({
  container: { flex: 1 },
  centerContainer: {
    flex: 1,
    justifyContent: "center",
    alignItems: "center",
    padding: 20,
  },
  loadingText: { marginTop: 12, fontSize: 16 },
  errorText: {
    fontSize: 18,
    marginTop: 16,
    marginBottom: 24,
    textAlign: "center",
  },
  backButton: { paddingHorizontal: 24, paddingVertical: 12, borderRadius: 16 },
  backButtonText: { color: "#fff", fontSize: 16, fontWeight: "700" },

  // Header
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 16,
    paddingTop: 16,
    paddingBottom: 10,
    gap: 8,
  },
  backIcon: { padding: 6 },
  headerCenter: {
    flexDirection: "row",
    alignItems: "center",
    flex: 1,
    gap: 8,
  },
  headerTitle: {
    fontSize: 16,
    fontWeight: "700",
    flex: 1,
  },
  headerButton: { padding: 6 },

  // Tabs
  tabsContainer: {
    paddingHorizontal: 16,
    paddingBottom: 8,
    gap: 4,
  },
  tab: {
    flexDirection: "row",
    alignItems: "center",
    paddingVertical: 10,
    paddingHorizontal: 12,
    gap: 6,
  },
  tabText: { fontSize: 13, fontWeight: "700" },

  // Scroll
  scrollView: { flex: 1 },
  scrollContent: { padding: 16, paddingBottom: 30 },

  // Content card
  contentCard: {
    borderRadius: 20,
    padding: 18,
    borderWidth: 1,
    marginBottom: 18,
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.05,
    shadowRadius: 16,
    elevation: 3,
  },

  // Category header
  categoryHeader: {
    marginBottom: 16,
    paddingBottom: 14,
    borderBottomWidth: 1,
    borderBottomColor: "#E2E8F0",
  },
  categoryBadgeLarge: {
    flexDirection: "row",
    alignItems: "center",
    alignSelf: "flex-start",
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 12,
    gap: 6,
  },
  categoryBadgeLargeText: {
    fontSize: 13,
    fontWeight: "700",
  },
  categoryConfidence: {
    fontSize: 12,
    fontWeight: "600",
    opacity: 0.85,
  },
  domainText: {
    fontSize: 12,
    fontStyle: "italic",
    marginTop: 6,
    marginLeft: 4,
  },

  // Fields
  field: {
    flexDirection: "row",
    alignItems: "flex-start",
    marginBottom: 16,
    gap: 10,
  },
  fieldContent: { flex: 1 },
  fieldHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 4,
  },
  fieldLabel: {
    fontSize: 12,
    fontWeight: "700",
    textTransform: "uppercase",
    letterSpacing: 0.5,
  },
  fieldValue: {
    fontSize: 15,
    lineHeight: 22,
  },
  copyButton: {
    padding: 6,
  },

  // Confidence badge
  confidenceBadge: {
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 10,
  },
  confidenceText: {
    fontSize: 11,
    fontWeight: "700",
  },

  // Keywords
  keywordContainer: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
    marginTop: 6,
  },
  keyword: {
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 16,
  },
  keywordText: { fontSize: 13, fontWeight: "600" },

  // Notes
  notesSection: {
    marginTop: 8,
    paddingTop: 14,
    borderTopWidth: 1,
    borderTopColor: "#E2E8F0",
  },
  notesHeader: {
    flexDirection: "row",
    alignItems: "center",
    marginBottom: 10,
    gap: 6,
  },
  notesTitle: { fontSize: 14, fontWeight: "700", flex: 1 },
  notesInput: {
    borderWidth: 1,
    borderRadius: 12,
    padding: 12,
    fontSize: 14,
    minHeight: 100,
    textAlignVertical: "top",
  },
  notesActions: {
    flexDirection: "row",
    justifyContent: "flex-end",
    marginTop: 10,
    gap: 10,
  },
  notesActionBtn: {
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: "transparent",
  },
  notesActionText: { fontSize: 13, fontWeight: "700" },
  notesText: { fontSize: 14, lineHeight: 22, fontStyle: "italic" },

  // Abstract
  summaryBox: {
    backgroundColor: "rgba(59, 130, 246, 0.08)",
    borderRadius: 12,
    padding: 12,
    marginBottom: 16,
    borderLeftWidth: 3,
    borderLeftColor: "#3B82F6",
  },
  summaryHeader: {
    flexDirection: "row",
    alignItems: "center",
    marginBottom: 6,
    gap: 6,
  },
  summaryTitle: { fontSize: 13, fontWeight: "700" },
  summaryText: { fontSize: 14, lineHeight: 22 },
  abstractText: { fontSize: 15, lineHeight: 24, marginTop: 4 },

  // ML section
  mlSectionHeader: {
    flexDirection: "row",
    alignItems: "center",
    marginBottom: 16,
    gap: 8,
  },
  mlSectionTitle: { fontSize: 17, fontWeight: "800", flex: 1 },
  mlBlock: { marginBottom: 18 },
  mlBlockTitle: {
    fontSize: 11,
    fontWeight: "700",
    marginBottom: 8,
    textTransform: "uppercase",
    letterSpacing: 0.5,
  },
  mlCategoryCard: {
    borderRadius: 14,
    padding: 14,
    borderWidth: 1,
  },
  mlCategoryTop: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    marginBottom: 10,
  },
  mlCategoryName: { fontSize: 18, fontWeight: "800" },
  mlConfidenceLarge: { fontSize: 22, fontWeight: "800" },
  confidenceBar: {
    height: 8,
    borderRadius: 4,
    overflow: "hidden",
  },
  confidenceBarFill: {
    height: "100%",
    borderRadius: 4,
  },
  mlDomainValue: { fontSize: 15, fontWeight: "600", lineHeight: 22 },

  // Scores
  scoreRow: {
    flexDirection: "row",
    alignItems: "center",
    marginBottom: 10,
    gap: 10,
  },
  scoreLabel: { fontSize: 12, fontWeight: "600", width: 110 },
  scoreBarContainer: {
    flex: 1,
    height: 8,
    borderRadius: 4,
    overflow: "hidden",
  },
  scoreBarFill: {
    height: "100%",
    borderRadius: 4,
  },
  scoreValue: {
    fontSize: 12,
    fontWeight: "700",
    width: 40,
    textAlign: "right",
  },

  // Embedding
  embeddingInfo: {
    flexDirection: "row",
    alignItems: "center",
    padding: 12,
    borderRadius: 12,
    borderWidth: 1,
    gap: 10,
  },
  embeddingText: { fontSize: 14, fontWeight: "700" },
  embeddingSubtext: { fontSize: 12, marginLeft: "auto" },

  // Version badge
  versionBadge: {
    flexDirection: "row",
    alignItems: "center",
    alignSelf: "flex-start",
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 12,
    gap: 6,
  },
  versionText: { fontSize: 13, fontWeight: "700" },

  // Server ID
  serverIdBox: {
    flexDirection: "row",
    alignItems: "center",
    alignSelf: "flex-start",
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 10,
    gap: 6,
  },
  serverIdText: { fontSize: 14, fontWeight: "600", fontFamily: "monospace" },

  // Feedback button
  feedbackButton: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    padding: 14,
    borderRadius: 12,
    borderWidth: 1,
    gap: 8,
    marginTop: 12,
  },
  feedbackButtonText: { fontSize: 14, fontWeight: "700" },

  // Entities
  entitiesSubtitle: { fontSize: 13, marginBottom: 16, lineHeight: 20 },
  entitiesGroup: { marginBottom: 18 },
  entitiesGroupHeader: {
    flexDirection: "row",
    alignItems: "center",
    marginBottom: 10,
    gap: 8,
  },
  entityTypeBadge: {
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 10,
  },
  entityTypeText: { fontSize: 12, fontWeight: "700" },
  entityCount: { fontSize: 12, fontWeight: "600" },
  entitiesList: { gap: 8 },
  entityItem: {
    flexDirection: "row",
    alignItems: "center",
    padding: 12,
    borderRadius: 12,
    borderWidth: 1,
    gap: 10,
  },
  entityDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
  },
  entityText: { fontSize: 14, flex: 1, lineHeight: 20 },
  entityScore: { fontSize: 12, fontWeight: "700", color: "#6B7280" },

  // References
  referencesContainer: {
    marginTop: 18,
    borderTopWidth: 1,
    borderTopColor: "#E2E8F0",
    paddingTop: 16,
  },
  referencesTitle: {
    fontSize: 16,
    fontWeight: "700",
    marginBottom: 12,
  },
  referenceItem: {
    flexDirection: "row",
    marginBottom: 10,
    padding: 12,
    borderRadius: 12,
    borderWidth: 1,
    gap: 10,
  },
  referenceIdx: {
    fontSize: 13,
    fontWeight: "800",
    width: 35,
  },
  referenceText: {
    fontSize: 13,
    lineHeight: 20,
    flex: 1,
  },

  // Sections
  sectionContainer: {
    marginBottom: 20,
    paddingBottom: 12,
    borderBottomWidth: 1,
    borderBottomColor: "#E2E8F0",
  },
  sectionTitle: {
    fontSize: 17,
    fontWeight: "700",
    marginBottom: 8,
  },
  sectionContent: {
    fontSize: 15,
    lineHeight: 22,
  },

  // Empty state
  emptyState: {
    alignItems: "center",
    padding: 30,
  },
  emptyStateText: { fontSize: 14, marginTop: 12, textAlign: "center" },
});