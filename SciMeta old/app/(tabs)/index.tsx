import { IconSymbol } from '@/components/ui/icon-symbol';
import { Colors } from '@/constants/theme';
import { useColorScheme } from '@/hooks/use-color-scheme';
import { analyzeDocument } from '@/services/gemini-api';
import { getStoredPublications, savePublication } from '@/services/publication-storage';
import type { Publication } from '@/types/publication';
import * as DocumentPicker from 'expo-document-picker';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Animated,
  Easing,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

const ALLOWED_FILE_EXTENSIONS = ['pdf', 'docx', 'txt'] as const;
type AllowedFileExtension = (typeof ALLOWED_FILE_EXTENSIONS)[number];

function getFileExtension(fileName: string): string | null {
  const parts = fileName.split('.');
  return parts.length > 1 ? parts.pop()?.toLowerCase() ?? null : null;
}

export default function HomeScreen() {
  const colorScheme = useColorScheme();
  const colors = Colors[colorScheme ?? 'light'];

  const [file, setFile] = useState<DocumentPicker.DocumentPickerResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [recentPublications, setRecentPublications] = useState<Publication[]>([]);
  const [totalCount, setTotalCount] = useState(0);

  // Анимации
  const fadeAnim = useRef(new Animated.Value(0)).current;
  const scaleAnim = useRef(new Animated.Value(0.9)).current;

  // Функция загрузки последних публикаций
  const loadRecentPublications = useCallback(async () => {
    try {
      const publications = await getStoredPublications();
      setRecentPublications(publications.slice(0, 5));
      setTotalCount(publications.length);
    } catch (error) {
      console.error('Failed to load publications', error);
      setRecentPublications([]);
      setTotalCount(0);
    }
  }, []);

  // Загружаем при монтировании (для анимации)
  useEffect(() => {
    loadRecentPublications();
    Animated.parallel([
      Animated.timing(fadeAnim, {
        toValue: 1,
        duration: 600,
        useNativeDriver: true,
        easing: Easing.out(Easing.cubic),
      }),
      Animated.spring(scaleAnim, {
        toValue: 1,
        friction: 8,
        tension: 40,
        useNativeDriver: true,
      }),
    ]).start();
  }, [fadeAnim, loadRecentPublications, scaleAnim]);

  // Загружаем при каждом возвращении на экран
  useFocusEffect(
    useCallback(() => {
      loadRecentPublications();
    }, [loadRecentPublications])
  );

  const pickDocument = async () => {
    try {
      const result = await DocumentPicker.getDocumentAsync({
        type: [
          'application/pdf',
          'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
          'text/plain',
        ],
        copyToCacheDirectory: true,
      });

      if (result.canceled) return;

      const selectedFile = result.assets?.[0];
      if (!selectedFile?.uri || !selectedFile.name) {
        Alert.alert('Қате', 'Құжат дұрыс таңдалмады. Таңдауды қайталап көріңіз.');
        return;
      }

      const extension = getFileExtension(selectedFile.name);
      if (!extension || !ALLOWED_FILE_EXTENSIONS.includes(extension as AllowedFileExtension)) {
        Alert.alert('Қате', 'Қолдау көрсетілмейтін файл түрі. PDF, DOCX немесе TXT таңдаңыз.');
        return;
      }

      setFile(result);
    } catch (error) {
      console.error('Document pick error', error);
      Alert.alert('Қате', 'Құжатты таңдау кезінде қате пайда болды');
    }
  };

  const handleAnalyze = async () => {
    if (!file || file.canceled) return;

    const selectedFile = file.assets?.[0];
    if (!selectedFile?.uri || !selectedFile.name) {
      Alert.alert('Қате', 'Таңдалған файл дұрыс емес. Басқа файлды таңдаңыз.');
      return;
    }

    setLoading(true);
    try {
      const metadata = await analyzeDocument(selectedFile.uri, selectedFile.name);

      const extension = getFileExtension(selectedFile.name) ?? 'pdf';
      const fileType = extension === 'docx' ? 'docx' : extension === 'txt' ? 'txt' : 'pdf';

      const newId = Date.now().toString();
      const newPublication: Publication = {
        id: newId,
        ...metadata,
        fileType,
      };

      await savePublication(newPublication);
      await loadRecentPublications();
      router.push(`/details/${newId}`);
    } catch (error: any) {
      Alert.alert('Қате', `Құжатты талдау кезінде қате пайда болды: ${error?.message ?? 'Белгісіз қате'}`);
    } finally {
      setLoading(false);
      setFile(null);
    }
  };

  const onRefresh = async () => {
    setRefreshing(true);
    await loadRecentPublications();
    setRefreshing(false);
  };

  const goToLibrary = () => {
    router.push('/(tabs)/library');
  };

  const getFileIcon = (fileType: string) => {
    switch (fileType) {
      case 'pdf': return 'pdf.fill';
      case 'docx': return 'doc.fill';
      case 'txt': return 'text.fill';
      default: return 'doc.fill';
    }
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={['top', 'left', 'right']}>
      <ScrollView
        contentContainerStyle={styles.scrollContainer}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.tint} />
        }>
        <Animated.View
          style={[
            styles.content,
            {
              opacity: fadeAnim,
              transform: [{ scale: scaleAnim }],
            },
          ]}>
          {/* Логотип и заголовок */}
          <View style={[styles.heroCard, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}>            
            <View style={styles.logoContainer}>
              <IconSymbol name="doc.text.fill" size={60} color={colors.tint} />
              <View style={styles.logoTextGroup}>
                <Text style={[styles.logo, { color: colors.text }]}>SciMeta</Text>
                <Text style={[styles.tagline, { color: colors.icon }]}>
                  Ғылыми жарияланымдардың метамәліметін ML+NLP арқылы автоматты түрде талдау және құрылымдау
                </Text>
              </View>
            </View>

            <View style={styles.featuresContainer}>
              <View style={styles.featureItem}>
                <IconSymbol name="doc.fill" size={24} color={colors.tint} />
                <Text style={[styles.featureText, { color: colors.text }]}>
                  Метамәліметтерді автоматты түрде шығару (title, authors, abstract, keywords, sections, references)
                </Text>
              </View>
              <View style={styles.featureItem}>
                <IconSymbol name="tag.fill" size={24} color={colors.tint} />
                <Text style={[styles.featureText, { color: colors.text }]}>
                  ML негізінде ғылыми сала мен тақырып бойынша классификация
                </Text>
              </View>
              <View style={styles.featureItem}>
                <IconSymbol name="square.and.arrow.up" size={24} color={colors.tint} />
                <Text style={[styles.featureText, { color: colors.text }]}>
                  JSON/BibTeX/XML/Dublin Core экспорт
                </Text>
              </View>
            </View>
          </View>

          {/* Статистика */}
          <View style={[styles.statsContainer, { borderColor: colors.border, backgroundColor: colors.cardBackground }]}>
            <Text style={[styles.statsText, { color: colors.text }]}>
              Барлығы өңделген: <Text style={{ fontWeight: 'bold', color: colors.tint }}>{totalCount}</Text> жарияланым
            </Text>
          </View>

          {/* Кнопка выбора файла */}
          <TouchableOpacity
            style={[styles.button, { backgroundColor: colors.tint }]}
            onPress={pickDocument}
            disabled={loading}
            activeOpacity={0.8}>
            <IconSymbol name="arrow.up.doc.fill" size={24} color="#fff" style={styles.buttonIcon} />
            <Text style={styles.buttonText}>Құжатты таңдау</Text>
          </TouchableOpacity>

          {/* Информация о выбранном файле */}
          {file && !file.canceled && (
            <View
              style={[
                styles.fileInfo,
                { borderColor: colors.border, backgroundColor: colors.cardBackground },
              ]}>
              <IconSymbol name="doc.fill" size={24} color={colors.tint} />
              <View style={styles.fileDetails}>
                <Text style={[styles.fileName, { color: colors.text }]} numberOfLines={1}>
                  {file.assets[0].name}
                </Text>
                <Text style={[styles.fileSize, { color: colors.icon }]}>
                  {(file.assets[0].size! / 1024).toFixed(1)} KB
                </Text>
              </View>
              {!loading && (
                <TouchableOpacity onPress={() => setFile(null)}>
                  <IconSymbol name="xmark" size={20} color={colors.icon} />
                </TouchableOpacity>
              )}
            </View>
          )}

          {/* Кнопка анализа */}
          {file && !file.canceled && !loading && (
            <TouchableOpacity
              style={[styles.analyzeButton, { backgroundColor: colors.tint }]}
              onPress={handleAnalyze}
              activeOpacity={0.8}>
              <IconSymbol name="checkmark" size={24} color="#fff" style={styles.buttonIcon} />
              <Text style={styles.buttonText}>Талдау</Text>
            </TouchableOpacity>
          )}

          {/* Индикатор загрузки */}
          {loading && (
            <View style={styles.loading}>
              <ActivityIndicator size="large" color={colors.tint} />
              <Text style={[styles.loadingText, { color: colors.icon }]}>Талдануда...</Text>
            </View>
          )}

          {/* Блок последних публикаций */}
          {recentPublications.length > 0 && (
            <View style={styles.recentSection}>
              <View style={styles.recentHeader}>
                <Text style={[styles.recentTitleHeader, { color: colors.text }]}>Соңғы жарияланымдар</Text>
                <TouchableOpacity onPress={goToLibrary}>
                  <Text style={[styles.recentSeeAll, { color: colors.tint }]}>Барлығы</Text>
                </TouchableOpacity>
              </View>

              <View style={styles.recentListVertical}>
                {recentPublications.map((item) => (
                  <TouchableOpacity
                    key={item.id}
                    style={[styles.recentCardVertical, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}
                    onPress={() => router.push(`/details/${item.id}`)}
                    activeOpacity={0.7}>
                    <IconSymbol name={getFileIcon(item.fileType)} size={28} color={colors.tint} style={styles.recentIcon} />
                    <View style={styles.recentCardContent}>
                      <Text style={[styles.recentTitle, { color: colors.text }]} numberOfLines={1}>
                        {item.title}
                      </Text>
                      <Text style={[styles.recentMeta, { color: colors.icon }]} numberOfLines={1}>
                        {item.authors?.join(', ')} • {item.year}
                      </Text>
                    </View>
                  </TouchableOpacity>
                ))}
              </View>
            </View>
          )}

          {/* Пустое состояние */}
          {recentPublications.length === 0 && !loading && (
            <View style={styles.emptyRecent}>
              <IconSymbol name="books.vertical.fill" size={40} color={colors.icon} />
              <Text style={[styles.emptyRecentText, { color: colors.icon }]}>
                Әзірге ешқандай жарияланым жоқ. Бірінші құжатты жүктеңіз!
              </Text>
            </View>
          )}
        </Animated.View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  scrollContainer: { flexGrow: 1 },
  content: { flex: 1, width: '100%', alignItems: 'center', padding: 20 },
  heroCard: {
    width: '100%',
    borderWidth: 1,
    borderRadius: 24,
    padding: 22,
    marginBottom: 24,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 12 },
    shadowOpacity: 0.06,
    shadowRadius: 16,
    elevation: 4,
  },
  logoContainer: { flexDirection: 'row', alignItems: 'center' },
  logoTextGroup: { marginLeft: 14, flex: 1 },
  logo: { fontSize: 40, fontWeight: '800', letterSpacing: 1 },
  tagline: { fontSize: 15, lineHeight: 22, marginTop: 8 },
  featuresContainer: { width: '100%', marginTop: 24 },
  featureItem: { flexDirection: 'row', alignItems: 'flex-start', marginBottom: 14, paddingRight: 8 },
  featureText: { fontSize: 15, lineHeight: 22, marginLeft: 12, flex: 1 },
  statsContainer: { width: '100%', borderWidth: 1, borderRadius: 20, padding: 18, marginBottom: 20, alignItems: 'center' },
  statsText: { fontSize: 17, lineHeight: 24, textAlign: 'center' },
  button: {
    flexDirection: 'row',
    paddingHorizontal: 28,
    paddingVertical: 15,
    borderRadius: 16,
    marginBottom: 16,
    width: '100%',
    alignItems: 'center',
    justifyContent: 'center',
  },
  buttonIcon: { marginRight: 10 },
  buttonText: { color: '#fff', fontSize: 17, fontWeight: '700' },
  fileInfo: { flexDirection: 'row', alignItems: 'center', borderWidth: 1, borderRadius: 16, padding: 16, width: '100%', marginBottom: 18 },
  fileDetails: { flex: 1, marginLeft: 14 },
  fileName: { fontSize: 16, fontWeight: '700', marginBottom: 4 },
  fileSize: { fontSize: 14, color: '#6B7280' },
  analyzeButton: {
    flexDirection: 'row',
    paddingHorizontal: 28,
    paddingVertical: 15,
    borderRadius: 16,
    width: '100%',
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 20,
  },
  loading: { marginTop: 10, marginBottom: 20, alignItems: 'center' },
  loadingText: { marginTop: 10, fontSize: 16 },
  recentSection: { width: '100%', marginTop: 10 },
  recentHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 },
  recentTitleHeader: { fontSize: 18, fontWeight: '800' },
  recentSeeAll: { fontSize: 15, fontWeight: '700' },
  recentListVertical: { marginTop: 8 },
  recentCardVertical: {
    flexDirection: 'row',
    alignItems: 'center',
    borderWidth: 1,
    borderRadius: 18,
    padding: 16,
    marginBottom: 14,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.05,
    shadowRadius: 16,
    elevation: 3,
  },
  recentIcon: { marginRight: 12 },
  recentCardContent: { flex: 1 },
  recentTitle: { fontSize: 16, fontWeight: '600', marginBottom: 2 },
  recentMeta: { fontSize: 14 },
  emptyRecent: {
    width: '100%',
    borderWidth: 1,
    borderRadius: 20,
    borderStyle: 'dashed',
    padding: 28,
    alignItems: 'center',
  },
  emptyRecentText: { marginTop: 16, fontSize: 16, textAlign: 'center', lineHeight: 24 },
});