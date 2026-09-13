import { IconSymbol } from '@/components/ui/icon-symbol';
import { Colors } from '@/constants/theme';
import { useColorScheme } from '@/hooks/use-color-scheme';
import { getStoredPublications, deletePublication as removePublication } from '@/services/publication-storage';
import type { Publication } from '@/types/publication';
import { router, useFocusEffect } from 'expo-router';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
    ActivityIndicator,
    Alert,
    Animated,
    FlatList,
    RefreshControl,
    StyleSheet,
    Text,
    TextInput,
    TouchableOpacity,
    View,
} from 'react-native';
import { Swipeable } from 'react-native-gesture-handler';
import { SafeAreaView } from 'react-native-safe-area-context';

// Publication data is normalized through shared storage helpers.

export default function LibraryScreen() {
  const colorScheme = useColorScheme();
  const colors = Colors[colorScheme ?? 'light'];

  const [publications, setPublications] = useState<Publication[]>([]);
  const [filteredPublications, setFilteredPublications] = useState<Publication[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [sortBy, setSortBy] = useState<'date' | 'title'>('date');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');

  // Анимации
  const fadeAnim = useRef(new Animated.Value(0)).current;
  const slideAnim = useRef(new Animated.Value(30)).current;

  // Загрузка публикаций из AsyncStorage с нормализацией
  const loadPublications = useCallback(async () => {
    setLoading(true);
    try {
      setPublications(await getStoredPublications());
    } catch (error) {
      console.error('Load publications error', error);
      Alert.alert('Қате', 'Деректерді жүктеу кезінде қате пайда болды');
    } finally {
      setLoading(false);
    }
  }, []);

  // Первоначальная загрузка и анимация
  useEffect(() => {
    loadPublications();
    Animated.parallel([
      Animated.timing(fadeAnim, { toValue: 1, duration: 500, useNativeDriver: true }),
      Animated.timing(slideAnim, { toValue: 0, duration: 500, useNativeDriver: true }),
    ]).start();
  }, [fadeAnim, loadPublications, slideAnim]);

  // Перезагружаем при фокусе экрана
  useFocusEffect(
    useCallback(() => {
      loadPublications();
    }, [loadPublications])
  );

  // Применяем фильтрацию и сортировку
  const applyFilterAndSort = useCallback(() => {
    let filtered = [...publications];

    if (searchQuery.trim()) {
      const query = searchQuery.toLowerCase();
      filtered = filtered.filter(
        (pub) =>
          pub.title.toLowerCase().includes(query) ||
          pub.authors.join(', ').toLowerCase().includes(query)
      );
    }

    filtered.sort((a, b) => {
      if (sortBy === 'date') {
        return sortOrder === 'asc' ? a.year - b.year : b.year - a.year;
      } else {
        return sortOrder === 'asc'
          ? a.title.localeCompare(b.title)
          : b.title.localeCompare(a.title);
      }
    });

    setFilteredPublications(filtered);
  }, [publications, searchQuery, sortBy, sortOrder]);

  useEffect(() => {
    applyFilterAndSort();
  }, [applyFilterAndSort]);

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    await loadPublications();
    setRefreshing(false);
  }, [loadPublications]);

  const handleDeletePublication = (id: string) => {
    Alert.alert('Жою', 'Бұл жарияланымды жойғыңыз келе ме?', [
      { text: 'Болдырмау', style: 'cancel' },
      {
        text: 'Жою',
        style: 'destructive',
        onPress: async () => {
          const updated = await removePublication(id);
          setPublications(updated);
        },
      },
    ]);
  };

  const renderRightActions = (id: string) => (
    <TouchableOpacity
      style={[styles.deleteButton, { backgroundColor: colors.error || '#ef4444' }]}
      onPress={() => handleDeletePublication(id)}>
      <IconSymbol name="trash.fill" size={24} color="#fff" />
    </TouchableOpacity>
  );

  const navigateToDetails = (id: string) => {
    router.push(`/details/${id}`);
  };

  // Компонент анимированной карточки с иконкой типа документа
  const AnimatedPublicationCard = ({ item, index }: { item: Publication; index: number }) => {
    const scale = useRef(new Animated.Value(0.8)).current;
    const opacity = useRef(new Animated.Value(0)).current;

    useEffect(() => {
      Animated.parallel([
        Animated.spring(scale, { toValue: 1, friction: 6, tension: 40, useNativeDriver: true }),
        Animated.timing(opacity, { toValue: 1, duration: 300, delay: index * 50, useNativeDriver: true }),
      ]).start();
    }, [index, opacity, scale]);

    // Выбираем иконку в зависимости от типа файла
    const getFileIcon = (fileType: string) => {
      switch (fileType) {
        case 'pdf': return 'pdf.fill';
        case 'docx': return 'doc.fill';
        case 'txt': return 'text.fill';
        default: return 'doc.fill';
      }
    };

    return (
      <Animated.View style={{ transform: [{ scale }], opacity }}>
        <Swipeable renderRightActions={() => renderRightActions(item.id)}>
          <TouchableOpacity
            style={[styles.card, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}
            onPress={() => navigateToDetails(item.id)}
            activeOpacity={0.7}>
            <IconSymbol name={getFileIcon(item.fileType)} size={28} color={colors.tint} style={styles.fileIcon} />
            <View style={styles.cardContent}>
              <Text style={[styles.cardTitle, { color: colors.text }]} numberOfLines={2}>
                {item.title}
              </Text>
              <Text style={[styles.cardAuthors, { color: colors.icon }]}>
                {item.authors.join(', ')} • {item.year}
              </Text>
            </View>
            <IconSymbol name="chevron.right" size={20} color={colors.icon} />
          </TouchableOpacity>
        </Swipeable>
      </Animated.View>
    );
  };

  const renderItem = ({ item, index }: { item: Publication; index: number }) => (
    <AnimatedPublicationCard item={item} index={index} />
  );

  const toggleSort = (type: 'date' | 'title') => {
    if (sortBy === type) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc');
    } else {
      setSortBy(type);
      setSortOrder('desc');
    }
  };

  const goToHome = () => {
    router.push('/(tabs)');
  };

  if (loading) {
    return (
      <View style={[styles.centerContainer, { backgroundColor: colors.background }]}>
        <ActivityIndicator size="large" color={colors.tint} />
        <Text style={[styles.loadingText, { color: colors.icon }]}>Жүктелуде...</Text>
      </View>
    );
  }

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={['top', 'left', 'right']}>
      <View style={[styles.container, { backgroundColor: colors.background }]}>
        <Animated.View style={[styles.header, { opacity: fadeAnim, transform: [{ translateY: slideAnim }] }]}>
          <Text style={[styles.headerTitle, { color: colors.text }]}>Кітапхана</Text>
          <Text style={[styles.headerCount, { color: colors.icon }]}>
            {filteredPublications.length} жарияланым
          </Text>
        </Animated.View>

        <Animated.View style={[styles.searchContainer, { borderColor: colors.border, opacity: fadeAnim }]}>
          <IconSymbol name="magnifyingglass" size={20} color={colors.icon} />
          <TextInput
            style={[styles.searchInput, { color: colors.text }]}
            placeholder="Іздеу..."
            placeholderTextColor={colors.icon}
            value={searchQuery}
            onChangeText={setSearchQuery}
          />
          {searchQuery !== '' && (
            <TouchableOpacity onPress={() => setSearchQuery('')}>
              <IconSymbol name="xmark" size={18} color={colors.icon} />
            </TouchableOpacity>
          )}
        </Animated.View>

        <Animated.View style={[styles.sortContainer, { opacity: fadeAnim }]}>
          <TouchableOpacity
            style={[styles.sortButton, sortBy === 'date' && styles.sortButtonActive]}
            onPress={() => toggleSort('date')}>
            <IconSymbol name="calendar" size={18} color={sortBy === 'date' ? colors.tint : colors.icon} />
            <Text style={[styles.sortText, { color: sortBy === 'date' ? colors.tint : colors.icon }]}>Күні</Text>
            {sortBy === 'date' && (
              <IconSymbol name={sortOrder === 'asc' ? 'chevron.up' : 'chevron.down'} size={16} color={colors.tint} />
            )}
          </TouchableOpacity>

          <TouchableOpacity
            style={[styles.sortButton, sortBy === 'title' && styles.sortButtonActive]}
            onPress={() => toggleSort('title')}>
            <IconSymbol name="tag.fill" size={18} color={sortBy === 'title' ? colors.tint : colors.icon} />
            <Text style={[styles.sortText, { color: sortBy === 'title' ? colors.tint : colors.icon }]}>Атауы</Text>
            {sortBy === 'title' && (
              <IconSymbol name={sortOrder === 'asc' ? 'chevron.up' : 'chevron.down'} size={16} color={colors.tint} />
            )}
          </TouchableOpacity>
        </Animated.View>

        {filteredPublications.length > 0 ? (
          <FlatList
            data={filteredPublications}
            keyExtractor={(item) => item.id}
            renderItem={renderItem}
            contentContainerStyle={styles.listContent}
            refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.tint} />}
            showsVerticalScrollIndicator={false}
          />
        ) : (
          <View style={styles.emptyContainer}>
            <IconSymbol name="books.vertical.fill" size={60} color={colors.icon} />
            <Text style={[styles.emptyText, { color: colors.text }]}>
              {searchQuery ? 'Ештеңе табылмады' : 'Әзірге ешқандай жарияланым жоқ'}
            </Text>
            {!searchQuery && (
              <TouchableOpacity style={[styles.emptyButton, { backgroundColor: colors.tint }]} onPress={goToHome}>
                <Text style={styles.emptyButtonText}>Бірінші құжатты жүктеу</Text>
              </TouchableOpacity>
            )}
          </View>
        )}
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1 },
  centerContainer: { flex: 1, justifyContent: 'center', alignItems: 'center', paddingHorizontal: 20 },
  loadingText: { marginTop: 12, fontSize: 16 },
  header: { paddingHorizontal: 20, paddingTop: 24, paddingBottom: 10 },
  headerTitle: { fontSize: 28, fontWeight: '800', marginBottom: 6 },
  headerCount: { fontSize: 14, color: '#64748B' },
  searchContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    borderWidth: 1,
    borderRadius: 18,
    marginHorizontal: 20,
    marginBottom: 16,
    paddingHorizontal: 14,
    paddingVertical: 10,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.04,
    shadowRadius: 16,
    elevation: 3,
  },
  searchInput: { flex: 1, marginLeft: 10, fontSize: 16, paddingVertical: 6 },
  sortContainer: { flexDirection: 'row', paddingHorizontal: 20, marginBottom: 16, flexWrap: 'wrap', gap: 10 },
  sortButton: {
    flexDirection: 'row',
    alignItems: 'center',
    marginRight: 12,
    paddingVertical: 10,
    paddingHorizontal: 14,
    borderRadius: 20,
    borderWidth: 1,
  },
  sortButtonActive: { backgroundColor: 'rgba(30, 75, 210, 0.12)', borderColor: 'rgba(30, 75, 210, 0.35)' },
  sortText: { marginHorizontal: 6, fontSize: 14, fontWeight: '600' },
  listContent: { paddingHorizontal: 20, paddingBottom: 30 },
  card: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    borderWidth: 1,
    borderRadius: 18,
    padding: 18,
    marginBottom: 14,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 10 },
    shadowOpacity: 0.05,
    shadowRadius: 20,
    elevation: 3,
  },
  fileIcon: { marginRight: 14 },
  cardContent: { flex: 1, marginRight: 14 },
  cardTitle: { fontSize: 16, fontWeight: '700', marginBottom: 6 },
  cardAuthors: { fontSize: 14, color: '#64748B' },
  deleteButton: {
    justifyContent: 'center',
    alignItems: 'center',
    width: 80,
    height: '90%',
    marginVertical: 4,
    borderRadius: 16,
    marginLeft: 8,
  },
  emptyContainer: { flex: 1, justifyContent: 'center', alignItems: 'center', paddingHorizontal: 40 },
  emptyText: { fontSize: 18, marginTop: 16, marginBottom: 24, textAlign: 'center', lineHeight: 26 },
  emptyButton: { paddingHorizontal: 24, paddingVertical: 12, borderRadius: 16 },
  emptyButtonText: { color: '#fff', fontSize: 16, fontWeight: '700' },
});