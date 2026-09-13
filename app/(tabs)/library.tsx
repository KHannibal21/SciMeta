import { IconSymbol, type IconSymbolName } from "@/components/ui/icon-symbol";
import { Colors } from "@/constants/theme";
import { useColorScheme } from "@/hooks/use-color-scheme";
import {
  deletePublication,
  getUniqueCategories,
  getUniqueLanguages,
  getUniqueYears,
  searchPublications,
  syncPublicationsFromServer,
  type PublicationFilters,
  type SortOptions,
} from "@/services/publication-storage";
import type { FileType, Publication } from "@/types/publication";
import {
  formatAuthors,
  formatConfidence,
  getCategoryColor,
  getFileIcon,
  getLanguageName,
} from "@/types/publication";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { router, useFocusEffect } from "expo-router";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Animated,
  FlatList,
  Modal,
  PanResponder,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

// ============================================================================
// КОНСТАНТАЛАР
// ============================================================================
const DEBOUNCE_DELAY = 300;
const SWIPE_HINT_KEY = "@scimeta/swipe_hint_shown";

const FILE_TYPES: { value: FileType | "all"; label: string; icon: IconSymbolName }[] = [
  { value: "all", label: "Барлығы", icon: "doc.fill" },
  { value: "pdf", label: "PDF", icon: "pdf.fill" },
  { value: "docx", label: "DOCX", icon: "doc.richtext.fill" },
  { value: "txt", label: "TXT", icon: "text.alignleft" },
];

const SORT_OPTIONS: {
  value: SortOptions["by"];
  label: string;
  icon: IconSymbolName;
  description: string;
}[] = [
  { value: "addedAt", label: "Қосылған күні", icon: "calendar", description: "Соңғы қосылғандар алдымен" },
  { value: "title", label: "Атауы", icon: "textformat", description: "Әліпби бойынша" },
  { value: "year", label: "Жылы", icon: "calendar", description: "Жылдар бойынша" },
  { value: "category", label: "Категория", icon: "tag.fill", description: "Категориялар бойынша" },
  { value: "confidence", label: "Сенімділік", icon: "chart.bar.fill", description: "ML сенімділігі бойынша" },
];

// ============================================================================
// SWIPE HINT
// ============================================================================
function SwipeHint({ onDismiss }: { onDismiss: () => void }) {
  const fadeAnim = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    Animated.sequence([
      Animated.delay(500),
      Animated.timing(fadeAnim, { toValue: 1, duration: 400, useNativeDriver: true }),
    ]).start();

    const timer = setTimeout(() => {
      Animated.timing(fadeAnim, { toValue: 0, duration: 400, useNativeDriver: true })
        .start(() => onDismiss());
    }, 4000);

    return () => clearTimeout(timer);
  }, [fadeAnim, onDismiss]);

  return (
    <Animated.View style={[styles.swipeHint, { opacity: fadeAnim }]}>
      <View style={styles.swipeHintContent}>
        <IconSymbol name="hand.point.up.left.fill" size={24} color="#FFFFFF" />
        <View style={styles.swipeHintText}>
          <Text style={styles.swipeHintTitle}>Солға сырғытыңыз</Text>
          <Text style={styles.swipeHintSubtitle}>Публикацияны жою үшін</Text>
        </View>
      </View>
      <View style={styles.swipeHintArrow}>
        <IconSymbol name="chevron.left" size={20} color="#FFFFFF" />
      </View>
    </Animated.View>
  );
}

// ============================================================================
// SORT MODAL
// ============================================================================
interface SortModalProps {
  visible: boolean;
  currentSort: SortOptions["by"];
  currentOrder: SortOptions["order"];
  onClose: () => void;
  onSelect: (by: SortOptions["by"], order: SortOptions["order"]) => void;
  colors: any;
}

function SortModal({ visible, currentSort, currentOrder, onClose, onSelect, colors }: SortModalProps) {
  const fadeAnim = useRef(new Animated.Value(0)).current;
  const slideAnim = useRef(new Animated.Value(300)).current;

  const [localSort, setLocalSort] = useState(currentSort);
  const [localOrder, setLocalOrder] = useState(currentOrder);

  useEffect(() => {
    if (visible) {
      setLocalSort(currentSort);
      setLocalOrder(currentOrder);
    }
  }, [visible, currentSort, currentOrder]);

  useEffect(() => {
    Animated.parallel([
      Animated.timing(fadeAnim, { toValue: visible ? 1 : 0, duration: 250, useNativeDriver: true }),
      Animated.timing(slideAnim, { toValue: visible ? 0 : 300, duration: 250, useNativeDriver: true }),
    ]).start();
  }, [visible, fadeAnim, slideAnim]);

  const handleSelectSort = (by: SortOptions["by"]) => {
    setLocalSort(by);
    onSelect(by, localOrder);
  };

  const handleSelectOrder = (order: SortOptions["order"]) => {
    setLocalOrder(order);
    onSelect(localSort, order);
  };

  if (!visible) return null;

  return (
    <Modal visible={visible} transparent animationType="none" onRequestClose={onClose}>
      <SafeAreaView edges={["top", "bottom", "left", "right"]} style={styles.modalSafeArea}>
        <Animated.View style={[styles.sortModal, { backgroundColor: colors.cardBackground, opacity: fadeAnim, transform: [{ translateY: slideAnim }] }]}>
          <View style={styles.sortModalHandle} />
          <View style={styles.sortModalHeader}>
            <Text style={[styles.sortModalTitle, { color: colors.text }]}>Сұрыптау</Text>
            <TouchableOpacity onPress={onClose} style={styles.sortModalCloseButton}>
              <IconSymbol name="xmark.circle.fill" size={32} color={colors.icon} />
            </TouchableOpacity>
          </View>

          <ScrollView style={styles.sortModalContent} showsVerticalScrollIndicator={false}>
            <Text style={[styles.sortSectionTitle, { color: colors.icon }]}>СҰРЫПТАУ ТҮРІ</Text>
            {SORT_OPTIONS.map((option) => {
              const isSelected = localSort === option.value;
              return (
                <TouchableOpacity
                  key={option.value}
                  style={[styles.sortOption, { backgroundColor: isSelected ? colors.tint + "15" : "transparent", borderColor: isSelected ? colors.tint + "40" : colors.border + "40" }]}
                  onPress={() => handleSelectSort(option.value)}
                  activeOpacity={0.7}
                >
                  <View style={[styles.sortOptionIconWrapper, { backgroundColor: isSelected ? colors.tint + "25" : colors.icon + "15" }]}>
                    <IconSymbol name={option.icon} size={18} color={isSelected ? colors.tint : colors.icon} />
                  </View>
                  <View style={styles.sortOptionText}>
                    <Text style={[styles.sortOptionLabel, { color: isSelected ? colors.tint : colors.text, fontWeight: isSelected ? "700" : "600" }]}>
                      {option.label}
                    </Text>
                    <Text style={[styles.sortOptionDesc, { color: colors.icon }]}>{option.description}</Text>
                  </View>
                  {isSelected && <IconSymbol name="checkmark.circle.fill" size={22} color={colors.tint} />}
                </TouchableOpacity>
              );
            })}

            <View style={styles.sortOrderSection}>
              <Text style={[styles.sortSectionTitle, { color: colors.icon }]}>РЕТТІЛІК</Text>
              <View style={styles.sortOrderButtons}>
                <TouchableOpacity
                  style={[styles.sortOrderButton, { backgroundColor: localOrder === "desc" ? colors.tint : colors.cardBackground, borderColor: localOrder === "desc" ? colors.tint : colors.border }]}
                  onPress={() => handleSelectOrder("desc")}
                >
                  <IconSymbol name="arrow.down" size={16} color={localOrder === "desc" ? "#FFFFFF" : colors.text} />
                  <Text style={[styles.sortOrderText, { color: localOrder === "desc" ? "#FFFFFF" : colors.text }]}>Кемуі бойынша</Text>
                </TouchableOpacity>
                <TouchableOpacity
                  style={[styles.sortOrderButton, { backgroundColor: localOrder === "asc" ? colors.tint : colors.cardBackground, borderColor: localOrder === "asc" ? colors.tint : colors.border }]}
                  onPress={() => handleSelectOrder("asc")}
                >
                  <IconSymbol name="arrow.up" size={16} color={localOrder === "asc" ? "#FFFFFF" : colors.text} />
                  <Text style={[styles.sortOrderText, { color: localOrder === "asc" ? "#FFFFFF" : colors.text }]}>Өсуі бойынша</Text>
                </TouchableOpacity>
              </View>
            </View>
          </ScrollView>

          <View style={[styles.sortModalFooter, { borderTopColor: colors.border + "40" }]}>
            <TouchableOpacity style={[styles.applyButton, { backgroundColor: colors.tint }]} onPress={onClose}>
              <IconSymbol name="checkmark" size={18} color="#FFFFFF" />
              <Text style={styles.applyButtonText}>Қолдану</Text>
            </TouchableOpacity>
          </View>
        </Animated.View>
      </SafeAreaView>
    </Modal>
  );
}

// ============================================================================
// КІТАПХАНА ЭКРАНЫ
// ============================================================================
export default function LibraryScreen() {
  const colorScheme = useColorScheme();
  const colors = Colors[colorScheme ?? "light"];

  const [publications, setPublications] = useState<Publication[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [isSearching, setIsSearching] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const [showSortModal, setShowSortModal] = useState(false);
  const [showSwipeHint, setShowSwipeHint] = useState(false);

  const [selectedFileType, setSelectedFileType] = useState<FileType | "all">("all");
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null);
  const [selectedLanguage, setSelectedLanguage] = useState<string | null>(null);
  const [selectedYear, setSelectedYear] = useState<number | null>(null);
  const [showFavoritesOnly, setShowFavoritesOnly] = useState(false);
  const [showSyncedOnly, setShowSyncedOnly] = useState(false);

  const [sortBy, setSortBy] = useState<SortOptions["by"]>("addedAt");
  const [sortOrder, setSortOrder] = useState<SortOptions["order"]>("desc");

  const [availableCategories, setAvailableCategories] = useState<string[]>([]);
  const [availableLanguages, setAvailableLanguages] = useState<string[]>([]);
  const [availableYears, setAvailableYears] = useState<number[]>([]);

  const [isSyncing, setIsSyncing] = useState(false);

  const fadeAnim = useRef(new Animated.Value(0)).current;
  const slideAnim = useRef(new Animated.Value(30)).current;
  const filtersAnim = useRef(new Animated.Value(0)).current;

  // ==========================================================================
  // ДЕРЕКТЕРДІ ЖҮКТЕУ
  // ==========================================================================
  const loadPublications = useCallback(async () => {
    try {
      const filters: PublicationFilters = {
        query: searchQuery.trim() || undefined,
        fileType: selectedFileType !== "all" ? selectedFileType : undefined,
        category: selectedCategory || undefined,
        language: selectedLanguage || undefined,
        year: selectedYear || undefined,
        isFavorite: showFavoritesOnly ? true : undefined,
        serverSynced: showSyncedOnly ? true : undefined,
      };

      const sort: SortOptions = { by: sortBy, order: sortOrder };
      const results = await searchPublications(filters, sort);
      setPublications(results);
    } catch (error) {
      console.error("❌ Публикацияларды жүктеу сәтсіз:", error);
      setPublications([]);
    } finally {
      setLoading(false);
      setRefreshing(false);
      setIsSearching(false);
    }
  }, [searchQuery, selectedFileType, selectedCategory, selectedLanguage, selectedYear, showFavoritesOnly, showSyncedOnly, sortBy, sortOrder]);

  const loadFilterOptions = useCallback(async () => {
    try {
      const [categories, languages, years] = await Promise.all([
        getUniqueCategories(),
        getUniqueLanguages(),
        getUniqueYears(),
      ]);
      setAvailableCategories(categories);
      setAvailableLanguages(languages);
      setAvailableYears(years);
    } catch (error) {
      console.error("❌ Сүзгі опцияларын жүктеу сәтсіз:", error);
    }
  }, []);

  // ==========================================================================
  // СЕРВЕРДЕН СИНХРОНДАУ
  // ==========================================================================
  const handleSyncFromServer = useCallback(async () => {
    if (isSyncing) return;
    setIsSyncing(true);
    try {
      const count = await syncPublicationsFromServer(200);
      Alert.alert("Синхрондау", count > 0 ? `${count} жаңа публикация серверден жүктелді.` : "Серверде жаңа публикациялар жоқ.");
      await loadPublications();
      await loadFilterOptions();
    } catch (error: any) {
      Alert.alert("Синхрондау қатесі", error?.message || "Белгісіз қате");
    } finally {
      setIsSyncing(false);
    }
  }, [isSyncing, loadPublications, loadFilterOptions]);

  // ==========================================================================
  // EFFECTS
  // ==========================================================================
  useEffect(() => {
    loadFilterOptions();
    Animated.parallel([
      Animated.timing(fadeAnim, { toValue: 1, duration: 500, useNativeDriver: true }),
      Animated.timing(slideAnim, { toValue: 0, duration: 500, useNativeDriver: true }),
    ]).start();
    checkSwipeHint();
  }, []);

  const checkSwipeHint = async () => {
    try {
      const shown = await AsyncStorage.getItem(SWIPE_HINT_KEY);
      if (!shown) {
        setShowSwipeHint(true);
        await AsyncStorage.setItem(SWIPE_HINT_KEY, "true");
      }
    } catch {}
  };

  useFocusEffect(
    useCallback(() => {
      loadPublications();
      loadFilterOptions();
    }, [loadPublications, loadFilterOptions])
  );

  // Debounce іздеу
  useEffect(() => {
    if (searchQuery.trim()) setIsSearching(true);
    const timer = setTimeout(loadPublications, DEBOUNCE_DELAY);
    return () => clearTimeout(timer);
  }, [searchQuery, loadPublications]);

  // Сүзгілер өзгергенде қайта жүктеу (без проверки loading)
  useEffect(() => {
    loadPublications();
  }, [selectedFileType, selectedCategory, selectedLanguage, selectedYear, showFavoritesOnly, showSyncedOnly, sortBy, sortOrder, loadPublications]);

  // Анимация фильтров
  useEffect(() => {
    Animated.spring(filtersAnim, { toValue: showFilters ? 1 : 0, friction: 8, tension: 40, useNativeDriver: true }).start();
  }, [showFilters, filtersAnim]);

  // ==========================================================================
  // ӘРЕКЕТТЕР
  // ==========================================================================
  const onRefresh = useCallback(() => {
    setRefreshing(true);
    loadPublications();
    loadFilterOptions();
  }, [loadPublications, loadFilterOptions]);

  const handleDelete = useCallback(async (id: string) => {
    Alert.alert("Публикацияны жою?", "Бұл әрекетті қайтару мүмкін емес.", [
      { text: "Болдырмау", style: "cancel" },
      {
        text: "Жою", style: "destructive",
        onPress: async () => {
          try {
            await deletePublication(id);
            Alert.alert("Жойылды", "Публикация локальды түрде және серверден жойылды.");
            await loadPublications();
            await loadFilterOptions();
          } catch (error) {
            Alert.alert("Қате", "Публикацияны жою мүмкін болмады");
          }
        },
      },
    ]);
  }, [loadPublications, loadFilterOptions]);

  const clearFilters = useCallback(() => {
    setSearchQuery("");
    setSelectedFileType("all");
    setSelectedCategory(null);
    setSelectedLanguage(null);
    setSelectedYear(null);
    setShowFavoritesOnly(false);
    setShowSyncedOnly(false);
  }, []);

  const handleSortSelect = (by: SortOptions["by"], order: SortOptions["order"]) => {
    setSortBy(by);
    setSortOrder(order);
  };

  const activeFiltersCount = useMemo(() => {
    return [
      selectedFileType !== "all",
      selectedCategory !== null,
      selectedLanguage !== null,
      selectedYear !== null,
      showFavoritesOnly,
      showSyncedOnly,
    ].filter(Boolean).length;
  }, [selectedFileType, selectedCategory, selectedLanguage, selectedYear, showFavoritesOnly, showSyncedOnly]);

  const hasActiveFilters = activeFiltersCount > 0 || searchQuery.trim() !== "";

  // ==========================================================================
  // RENDER КӨМЕКШІЛЕРІ
  // ==========================================================================
  const renderPublicationCard = ({ item }: { item: Publication }) => {
    const categoryColor = getCategoryColor(item.category, colors.tint);
    return (
      <SwipeToDelete onDelete={() => handleDelete(item.id)} tint={colors.tint}>
        <TouchableOpacity
          style={[styles.publicationCard, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}
          onPress={() => router.push(`/details/${item.id}`)}
          activeOpacity={0.7}
        >
          <View style={[styles.categoryAccent, { backgroundColor: categoryColor }]} />
          <View style={styles.cardHeader}>
            <View style={[styles.cardIconWrapper, { backgroundColor: colors.tint + "15" }]}>
              <IconSymbol name={getFileIcon(item.fileType) as IconSymbolName} size={20} color={colors.tint} />
            </View>
            <View style={styles.cardHeaderContent}>
              <Text style={[styles.cardTitle, { color: colors.text }]} numberOfLines={2}>{item.title}</Text>
              <Text style={[styles.cardAuthors, { color: colors.icon }]} numberOfLines={1}>{formatAuthors(item.authors, 3)}</Text>
            </View>
            {item.isFavorite && (
              <View style={styles.favoriteBadge}>
                <IconSymbol name="star.fill" size={16} color="#F59E0B" />
              </View>
            )}
          </View>
          <View style={styles.cardMeta}>
            {item.year && <MetaItem icon="calendar" text={String(item.year)} colors={colors} />}
            {item.language && <MetaItem icon="globe" text={getLanguageName(item.language)} colors={colors} />}
            {item.citationsCount > 0 && <MetaItem icon="quote.opening" text={String(item.citationsCount)} colors={colors} />}
            {item.serverId && <MetaItem icon="cloud.fill" text="Синхрондалған" colors={colors} tint />}
          </View>
          {item.category && (
            <View style={[styles.categoryBadge, { backgroundColor: categoryColor + "20" }]}>
              <View style={styles.categoryBadgeDot} />
              <Text style={[styles.categoryBadgeText, { color: categoryColor }]}>
                {item.category}{item.classificationConfidence ? ` • ${formatConfidence(item.classificationConfidence)}` : ""}
              </Text>
            </View>
          )}
          {item.keywords.length > 0 && (
            <View style={styles.keywordsContainer}>
              {item.keywords.slice(0, 3).map((keyword, idx) => (
                <View key={idx} style={[styles.keywordBadge, { backgroundColor: colors.tint + "12" }]}>
                  <Text style={[styles.keywordText, { color: colors.tint }]} numberOfLines={1}>{keyword}</Text>
                </View>
              ))}
              {item.keywords.length > 3 && <Text style={[styles.moreKeywords, { color: colors.icon }]}>+{item.keywords.length - 3}</Text>}
            </View>
          )}
        </TouchableOpacity>
      </SwipeToDelete>
    );
  };

  const MetaItem = ({ icon, text, colors, tint = false }: { icon: IconSymbolName; text: string; colors: any; tint?: boolean }) => (
    <View style={[styles.metaItem, { backgroundColor: tint ? colors.tint + "15" : colors.icon + "10" }]}>
      <IconSymbol name={icon} size={11} color={tint ? colors.tint : colors.icon} />
      <Text style={[styles.metaText, { color: tint ? colors.tint : colors.icon }]}>{text}</Text>
    </View>
  );

  const renderFilterChip = (label: string, selected: boolean, onPress: () => void, icon?: IconSymbolName) => (
    <TouchableOpacity
      key={label}
      style={[styles.filterChip, { backgroundColor: selected ? colors.tint : colors.cardBackground, borderColor: selected ? colors.tint : colors.border }]}
      onPress={onPress}
      activeOpacity={0.7}
    >
      {icon && <IconSymbol name={icon} size={12} color={selected ? "#FFFFFF" : colors.icon} />}
      <Text style={[styles.filterChipText, { color: selected ? "#FFFFFF" : colors.text }]} numberOfLines={1}>{label}</Text>
    </TouchableOpacity>
  );

  if (loading) {
    return (
      <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={["top", "left", "right"]}>
        <View style={styles.centerContainer}>
          <ActivityIndicator size="large" color={colors.tint} />
          <Text style={[styles.loadingText, { color: colors.icon }]}>Кітапхана жүктелуде...</Text>
        </View>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={["top", "left", "right"]}>
      <View style={styles.container}>
        {showSwipeHint && publications.length > 0 && <SwipeHint onDismiss={() => setShowSwipeHint(false)} />}

        <Animated.View style={[styles.header, { opacity: fadeAnim, transform: [{ translateY: slideAnim }] }]}>
          <View style={styles.headerContent}>
            <Text style={[styles.headerTitle, { color: colors.text }]}>Кітапхана</Text>
            <View style={styles.headerBadge}><Text style={[styles.headerBadgeText, { color: colors.tint }]}>{publications.length}</Text></View>
            <TouchableOpacity onPress={handleSyncFromServer} disabled={isSyncing} style={styles.syncButton}>
              {isSyncing ? <ActivityIndicator size="small" color={colors.tint} /> : <IconSymbol name="arrow.down.circle.fill" size={28} color={colors.tint} />}
            </TouchableOpacity>
          </View>
          <Text style={[styles.headerSubtitle, { color: colors.icon }]}>{publications.length === 1 ? "жарияланым" : "жарияланымдар"}</Text>
        </Animated.View>

        {/* Іздеу */}
        <Animated.View style={[styles.searchContainer, { opacity: fadeAnim, borderColor: searchQuery ? colors.tint + "60" : colors.border, backgroundColor: colors.cardBackground }]}>
          <IconSymbol name="magnifyingglass" size={18} color={searchQuery ? colors.tint : colors.icon} />
          <TextInput
            style={[styles.searchInput, { color: colors.text }]}
            placeholder="Атауы, авторлар, кілт сөздер..."
            placeholderTextColor={colors.icon}
            value={searchQuery}
            onChangeText={setSearchQuery}
            autoCapitalize="none"
            autoCorrect={false}
            returnKeyType="search"
          />
          {isSearching && searchQuery.trim() && <ActivityIndicator size="small" color={colors.tint} />}
          {searchQuery.trim() !== "" && !isSearching && (
            <TouchableOpacity onPress={() => setSearchQuery("")} style={styles.clearButton}>
              <IconSymbol name="xmark.circle.fill" size={20} color={colors.icon} />
            </TouchableOpacity>
          )}
        </Animated.View>

        {/* Сүзгі және сұрыптау */}
        <Animated.View style={[styles.filterToggleContainer, { opacity: fadeAnim }]}>
          <TouchableOpacity
            style={[styles.filterToggleButton, { backgroundColor: (showFilters || hasActiveFilters) ? colors.tint : colors.cardBackground, borderColor: (showFilters || hasActiveFilters) ? colors.tint : colors.border }]}
            onPress={() => setShowFilters(!showFilters)}
          >
            <IconSymbol name="slider.horizontal.3" size={16} color={(showFilters || hasActiveFilters) ? "#FFFFFF" : colors.text} />
            <Text style={[styles.filterToggleText, { color: (showFilters || hasActiveFilters) ? "#FFFFFF" : colors.text }]}>Сүзгілер</Text>
            {activeFiltersCount > 0 && (
              <View style={styles.activeFiltersBadge}><Text style={styles.activeFiltersBadgeText}>{activeFiltersCount}</Text></View>
            )}
          </TouchableOpacity>
          <TouchableOpacity style={[styles.sortButton, { backgroundColor: colors.cardBackground, borderColor: colors.border }]} onPress={() => setShowSortModal(true)}>
            <IconSymbol name="arrow.up.arrow.down" size={16} color={colors.text} />
            <Text style={[styles.sortButtonText, { color: colors.text }]} numberOfLines={1}>{SORT_OPTIONS.find(s => s.value === sortBy)?.label}</Text>
            <IconSymbol name="chevron.down" size={14} color={colors.icon} />
          </TouchableOpacity>
        </Animated.View>

        {/* Сүзгілер панелі */}
        {showFilters && (
          <Animated.View style={[styles.filtersPanel, { backgroundColor: colors.cardBackground, borderColor: colors.border, opacity: filtersAnim, transform: [{ translateY: filtersAnim.interpolate({ inputRange: [0, 1], outputRange: [-20, 0] }) }] }]}>
            {hasActiveFilters && (
              <View style={styles.clearFiltersHeader}>
                <Text style={[styles.clearFiltersText, { color: colors.icon }]}>Белсенді сүзгілер: {activeFiltersCount}</Text>
                <TouchableOpacity onPress={clearFilters} style={styles.clearFiltersInline}>
                  <Text style={[styles.clearFiltersInlineText, { color: colors.tint }]}>Тазалау</Text>
                </TouchableOpacity>
              </View>
            )}
            <ScrollView showsVerticalScrollIndicator={false}>
              <FilterSection title="ФАЙЛ ТҮРІ" colors={colors}>
                {FILE_TYPES.map(ft => renderFilterChip(ft.label, selectedFileType === ft.value, () => setSelectedFileType(ft.value), ft.icon))}
              </FilterSection>
              {availableCategories.length > 0 && (
                <FilterSection title="КАТЕГОРИЯ" colors={colors}>
                  {renderFilterChip("Барлығы", selectedCategory === null, () => setSelectedCategory(null))}
                  {availableCategories.map(cat => renderFilterChip(cat, selectedCategory === cat, () => setSelectedCategory(cat)))}
                </FilterSection>
              )}
              {availableLanguages.length > 0 && (
                <FilterSection title="ТІЛ" colors={colors}>
                  {renderFilterChip("Барлығы", selectedLanguage === null, () => setSelectedLanguage(null))}
                  {availableLanguages.map(lang => renderFilterChip(getLanguageName(lang), selectedLanguage === lang, () => setSelectedLanguage(lang)))}
                </FilterSection>
              )}
              {availableYears.length > 0 && (
                <FilterSection title="ЖЫЛ" colors={colors}>
                  {renderFilterChip("Барлығы", selectedYear === null, () => setSelectedYear(null))}
                  {availableYears.slice(0, 5).map(year => renderFilterChip(String(year), selectedYear === year, () => setSelectedYear(year)))}
                </FilterSection>
              )}
              <FilterSection title="АРНАЙЫ" colors={colors}>
                {renderFilterChip("Таңдаулы", showFavoritesOnly, () => setShowFavoritesOnly(!showFavoritesOnly), "star")}
                {renderFilterChip("Синхрондалған", showSyncedOnly, () => setShowSyncedOnly(!showSyncedOnly), "cloud.fill")}
              </FilterSection>
            </ScrollView>
          </Animated.View>
        )}

        <FlatList
          data={publications}
          keyExtractor={item => item.id}
          renderItem={renderPublicationCard}
          contentContainerStyle={[styles.listContent, publications.length === 0 && styles.listContentEmpty]}
          showsVerticalScrollIndicator={false}
          refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.tint} />}
          ListEmptyComponent={
            <View style={styles.emptyState}>
              <View style={[styles.emptyStateIconWrapper, { backgroundColor: colors.icon + "10" }]}>
                <IconSymbol name={hasActiveFilters ? "magnifyingglass" : "books.vertical.fill"} size={48} color={colors.icon} />
              </View>
              <Text style={[styles.emptyTitle, { color: colors.text }]}>{hasActiveFilters ? "Ештеңе табылмады" : "Кітапхана бос"}</Text>
              <Text style={[styles.emptyText, { color: colors.icon }]}>
                {hasActiveFilters ? "Сүзгілерді немесе іздеу сұранысын өзгертіп көріңіз" : "Басты экранда бірінші публикацияны жүктеңіз"}
              </Text>
              {hasActiveFilters && (
                <TouchableOpacity style={[styles.clearFiltersButton, { backgroundColor: colors.tint }]} onPress={clearFilters}>
                  <IconSymbol name="xmark.circle.fill" size={18} color="#FFFFFF" />
                  <Text style={styles.clearFiltersButtonText}>Сүзгілерді тазалау</Text>
                </TouchableOpacity>
              )}
            </View>
          }
        />

        <SortModal visible={showSortModal} currentSort={sortBy} currentOrder={sortOrder} onClose={() => setShowSortModal(false)} onSelect={handleSortSelect} colors={colors} />
      </View>
    </SafeAreaView>
  );
}

// ============================================================================
// КОМПОНЕНТТЕР
// ============================================================================
const FilterSection = ({ title, children, colors }: { title: string; children: React.ReactNode; colors: any }) => (
  <View style={styles.filterSection}>
    <Text style={[styles.filterSectionTitle, { color: colors.icon }]}>{title}</Text>
    <View style={styles.filterChipsContainer}>{children}</View>
  </View>
);

function SwipeToDelete({ onDelete, tint, children }: { onDelete: () => void; tint: string; children: React.ReactNode }) {
  const translateX = useRef(new Animated.Value(0)).current;
  const deleteOpacity = useRef(new Animated.Value(0)).current;

  const panResponder = useRef(
    PanResponder.create({
      onMoveShouldSetPanResponder: (_, gesture) => Math.abs(gesture.dx) > 20 && Math.abs(gesture.dy) < 20,
      onPanResponderMove: (_, gesture) => {
        if (gesture.dx < 0) {
          const value = Math.max(gesture.dx, -120);
          translateX.setValue(value);
          deleteOpacity.setValue(Math.min(Math.abs(value) / 120, 1));
        }
      },
      onPanResponderRelease: (_, gesture) => {
        if (gesture.dx < -80) {
          Animated.parallel([
            Animated.timing(translateX, { toValue: -120, duration: 200, useNativeDriver: true }),
            Animated.timing(deleteOpacity, { toValue: 1, duration: 200, useNativeDriver: true }),
          ]).start();
        } else {
          Animated.parallel([
            Animated.spring(translateX, { toValue: 0, friction: 7, useNativeDriver: true }),
            Animated.timing(deleteOpacity, { toValue: 0, duration: 150, useNativeDriver: true }),
          ]).start();
        }
      },
    })
  ).current;

  return (
    <View style={styles.swipeContainer}>
      <Animated.View style={[styles.deleteButtonWrapper, { opacity: deleteOpacity }]}>
        <TouchableOpacity style={[styles.deleteButton, { backgroundColor: "#EF4444" }]} onPress={onDelete} activeOpacity={0.8}>
          <IconSymbol name="trash.fill" size={22} color="#FFFFFF" />
          <Text style={styles.deleteButtonText}>Жою</Text>
        </TouchableOpacity>
      </Animated.View>
      <Animated.View style={[styles.swipeContent, { transform: [{ translateX }] }]} {...panResponder.panHandlers}>
        {children}
      </Animated.View>
    </View>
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
  },
  loadingText: { marginTop: 16, fontSize: 16, fontWeight: "500" },

  // Swipe Hint
  swipeHint: {
    position: "absolute",
    top: 100,
    left: 20,
    right: 20,
    zIndex: 1000,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    backgroundColor: "#1E293B" + "F5",
    padding: 14,
    borderRadius: 14,
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.2,
    shadowRadius: 16,
    elevation: 8,
  },
  swipeHintContent: {
    flexDirection: "row",
    alignItems: "center",
    flex: 1,
    gap: 12,
  },
  swipeHintText: { flex: 1 },
  swipeHintTitle: {
    color: "#FFFFFF",
    fontSize: 15,
    fontWeight: "700",
    marginBottom: 2,
  },
  swipeHintSubtitle: {
    color: "#FFFFFF" + "CC",
    fontSize: 13,
    fontWeight: "500",
  },
  swipeHintArrow: {
    width: 40,
    height: 40,
    borderRadius: 20,
    backgroundColor: "#FFFFFF" + "20",
    alignItems: "center",
    justifyContent: "center",
  },

  // Sort Modal
  modalSafeArea: {
    flex: 1,
    justifyContent: "flex-end",
    backgroundColor: "rgba(0, 0, 0, 0.5)",
  },
  sortModal: {
    maxHeight: "85%",
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    paddingBottom: 16,
  },
  sortModalHandle: {
    width: 40,
    height: 4,
    backgroundColor: "#000000" + "20",
    borderRadius: 2,
    alignSelf: "center",
    marginTop: 12,
    marginBottom: 8,
  },
  sortModalHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingHorizontal: 20,
    marginBottom: 8,
  },
  sortModalTitle: {
    fontSize: 22,
    fontWeight: "800",
  },
  sortModalCloseButton: {
    padding: 4,
  },
  sortModalContent: {
    paddingHorizontal: 20,
    maxHeight: "60%",
  },
  sortSectionTitle: {
    fontSize: 11,
    fontWeight: "800",
    textTransform: "uppercase",
    letterSpacing: 0.8,
    marginBottom: 10,
    marginTop: 8,
  },
  sortOption: {
    flexDirection: "row",
    alignItems: "center",
    padding: 14,
    borderRadius: 14,
    marginBottom: 8,
    borderWidth: 1,
    gap: 12,
  },
  sortOptionIconWrapper: {
    width: 40,
    height: 40,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
  },
  sortOptionText: { flex: 1 },
  sortOptionLabel: {
    fontSize: 15,
    marginBottom: 2,
  },
  sortOptionDesc: {
    fontSize: 12,
    fontWeight: "500",
  },
  sortOrderSection: {
    marginTop: 16,
    paddingTop: 8,
  },
  sortOrderButtons: {
    flexDirection: "row",
    gap: 10,
  },
  sortOrderButton: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    paddingVertical: 14,
    borderRadius: 12,
    borderWidth: 1,
    gap: 6,
    flex: 1,
  },
  sortOrderText: {
    fontSize: 14,
    fontWeight: "700",
  },
  sortModalFooter: {
    paddingHorizontal: 20,
    paddingTop: 16,
    marginTop: 8,
    borderTopWidth: 1,
  },
  applyButton: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    paddingVertical: 14,
    borderRadius: 14,
    gap: 8,
  },
  applyButtonText: {
    color: "#FFFFFF",
    fontSize: 16,
    fontWeight: "700",
  },

  // Тақырып
  header: {
    paddingHorizontal: 20,
    paddingTop: 16,
    paddingBottom: 12,
  },
  headerContent: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  headerTitle: { fontSize: 32, fontWeight: "800", letterSpacing: -0.5 },
  headerBadge: {
    backgroundColor: "#000000" + "10",
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 10,
  },
  headerBadgeText: { fontSize: 14, fontWeight: "800" },
  headerSubtitle: { fontSize: 15, marginTop: 4, fontWeight: "500" },

  // Синхрондау батырмасы
  syncButton: {
    marginLeft: 8,
    padding: 4,
  },

  // Іздеу
  searchContainer: {
    flexDirection: "row",
    alignItems: "center",
    marginHorizontal: 20,
    marginBottom: 12,
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: 14,
    borderWidth: 1,
    gap: 10,
  },
  searchInput: {
    flex: 1,
    fontSize: 16,
    padding: 0,
  },
  clearButton: { padding: 4 },

  // Сүзгі ауыстырғышы
  filterToggleContainer: {
    flexDirection: "row",
    paddingHorizontal: 20,
    marginBottom: 12,
    gap: 10,
  },
  filterToggleButton: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: 22,
    borderWidth: 1,
    gap: 8,
  },
  filterToggleText: { fontSize: 14, fontWeight: "700" },
  activeFiltersBadge: {
    backgroundColor: "#FFFFFF" + "30",
    minWidth: 20,
    height: 20,
    borderRadius: 10,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 6,
  },
  activeFiltersBadgeText: {
    color: "#FFFFFF",
    fontSize: 12,
    fontWeight: "800",
  },
  sortButton: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: 22,
    borderWidth: 1,
    gap: 6,
    marginLeft: "auto",
    maxWidth: "50%",
  },
  sortButtonText: {
    fontSize: 14,
    fontWeight: "700",
    flexShrink: 1,
  },

  // Сүзгілер панелі
  filtersPanel: {
    marginHorizontal: 20,
    marginBottom: 12,
    padding: 16,
    borderRadius: 18,
    borderWidth: 1,
    maxHeight: 400,
  },
  clearFiltersHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingBottom: 12,
    marginBottom: 12,
    borderBottomWidth: 1,
    borderBottomColor: "#000000" + "10",
  },
  clearFiltersText: { fontSize: 13, fontWeight: "600" },
  clearFiltersInline: { padding: 4 },
  clearFiltersInlineText: { fontSize: 13, fontWeight: "700" },
  filterSection: { marginBottom: 16 },
  filterSectionTitle: {
    fontSize: 11,
    fontWeight: "800",
    textTransform: "uppercase",
    letterSpacing: 0.8,
    marginBottom: 10,
  },
  filterChipsContainer: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
  },
  filterChip: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 12,
    paddingVertical: 7,
    borderRadius: 18,
    borderWidth: 1,
    gap: 6,
  },
  filterChipText: { fontSize: 13, fontWeight: "600" },
  filterChipCount: {
    minWidth: 18,
    height: 18,
    borderRadius: 9,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 5,
  },
  filterChipCountText: {
    fontSize: 11,
    fontWeight: "800",
  },

  // Тізім
  listContent: {
    paddingHorizontal: 20,
    paddingBottom: 20,
  },
  listContentEmpty: {
    flex: 1,
  },

  // Публикация карточкасы
  publicationCard: {
    borderRadius: 18,
    padding: 16,
    borderWidth: 1,
    marginBottom: 12,
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.06,
    shadowRadius: 12,
    elevation: 3,
    overflow: "hidden",
  },
  categoryAccent: {
    position: "absolute",
    left: 0,
    top: 0,
    bottom: 0,
    width: 4,
  },
  cardHeader: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 12,
    marginBottom: 12,
  },
  cardIconWrapper: {
    width: 44,
    height: 44,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
  },
  cardHeaderContent: { flex: 1 },
  cardTitle: {
    fontSize: 16,
    fontWeight: "700",
    lineHeight: 22,
    marginBottom: 4,
  },
  cardAuthors: { fontSize: 13, lineHeight: 18, fontWeight: "500" },
  favoriteBadge: {
    width: 32,
    height: 32,
    borderRadius: 16,
    backgroundColor: "#F59E0B" + "15",
    alignItems: "center",
    justifyContent: "center",
  },

  // Мета
  cardMeta: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
    marginBottom: 12,
  },
  metaItem: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 8,
  },
  metaText: { fontSize: 11, fontWeight: "700" },

  // Категория бейджді
  categoryBadge: {
    flexDirection: "row",
    alignItems: "center",
    alignSelf: "flex-start",
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 10,
    marginBottom: 10,
    gap: 6,
  },
  categoryBadgeDot: {
    width: 6,
    height: 6,
    borderRadius: 3,
    backgroundColor: "currentColor",
  },
  categoryBadgeText: { fontSize: 12, fontWeight: "700" },

  // Кілт сөздер
  keywordsContainer: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
    alignItems: "center",
  },
  keywordBadge: {
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 8,
  },
  keywordText: { fontSize: 11, fontWeight: "600" },
  moreKeywords: { fontSize: 11, fontWeight: "700" },

  // Swipe to delete
  swipeContainer: {
    position: "relative",
    overflow: "hidden",
    marginBottom: 12,
  },
  swipeContent: {
    position: "relative",
    zIndex: 2,
  },
  deleteButtonWrapper: {
    position: "absolute",
    right: 0,
    top: 0,
    bottom: 0,
    justifyContent: "center",
    alignItems: "center",
    zIndex: 1,
  },
  deleteButton: {
    width: 120,
    bottom: 12,
    height: "100%",
    justifyContent: "center",
    alignItems: "center",
    borderTopRightRadius: 18,
    borderBottomRightRadius: 18,
  },
  deleteButtonText: {
    color: "#FFFFFF",
    fontSize: 13,
    fontWeight: "800",
    marginTop: 4,
  },

  // Бос күй
  emptyState: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    paddingVertical: 60,
    paddingHorizontal: 40,
  },
  emptyStateIconWrapper: {
    width: 96,
    height: 96,
    borderRadius: 48,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 20,
  },
  emptyTitle: {
    fontSize: 22,
    fontWeight: "800",
    marginBottom: 8,
    textAlign: "center",
  },
  emptyText: {
    fontSize: 15,
    textAlign: "center",
    lineHeight: 22,
    marginBottom: 24,
    fontWeight: "500",
  },
  clearFiltersButton: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 20,
    paddingVertical: 12,
    borderRadius: 22,
    gap: 8,
  },
  clearFiltersButtonText: {
    color: "#FFFFFF",
    fontSize: 15,
    fontWeight: "700",
  },
});