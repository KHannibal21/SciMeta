import { IconSymbol, type IconSymbolName } from '@/components/ui/icon-symbol';
import { Colors } from '@/constants/theme';
import { useColorScheme } from '@/hooks/use-color-scheme';
import { getPublicationById } from '@/services/publication-storage';
import type { Publication } from '@/types/publication';
import * as Clipboard from 'expo-clipboard';
import * as FileSystem from 'expo-file-system/legacy';
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import * as Sharing from 'expo-sharing';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Animated,
  Share,
  StyleSheet,
  Text,
  TouchableOpacity,
  View
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

export default function DetailsScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const colorScheme = useColorScheme();
  const colors = Colors[colorScheme ?? 'light'];

  const [publication, setPublication] = useState<Publication | null>(null);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<'main' | 'abstract' | 'citations' | 'sections'>('main');

  // Анимации
  const fadeAnim = useRef(new Animated.Value(0)).current;
  const slideAnim = useRef(new Animated.Value(30)).current;

  const loadPublication = useCallback(async () => {
    setLoading(true);
    try {
      const found = await getPublicationById(id);
      setPublication(found);
    } catch (error) {
      console.error('Load publication error', error);
      Alert.alert('Қате', 'Деректерді жүктеу кезінде қате пайда болды');
    } finally {
      setLoading(false);
    }
  }, [id]);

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

  const copyToClipboard = async (text: string, label: string) => {
    await Clipboard.setStringAsync(text);
    Alert.alert('Көшірілді', `${label} буферге көшірілді`);
  };

  const getFileIcon = (fileType: string) => {
    switch (fileType) {
      case 'pdf': return 'pdf.fill';
      case 'docx': return 'doc.fill';
      case 'txt': return 'text.fill';
      default: return 'doc.fill';
    }
  };

  const exportAsJSON = async () => {
    if (!publication) return;
    const jsonString = JSON.stringify(publication, null, 2);
    const fileUri = FileSystem.documentDirectory + `${publication.id}.json`;
    await FileSystem.writeAsStringAsync(fileUri, jsonString);
    if (await Sharing.isAvailableAsync()) {
      await Sharing.shareAsync(fileUri);
    } else {
      Alert.alert('Экспорт', 'Бөлісу мүмкін емес');
    }
  };

  const exportAsBibTeX = () => {
    if (!publication) return;
    const authors = publication.authors.join(' and ');
    const keywords = publication.keywords?.join(', ') || '';
    const bibtex = `@article{${publication.id},
  title = {${publication.title}},
  author = {${authors}},
  year = {${publication.year}},
  doi = {${publication.doi || ''}},
  keywords = {${keywords}}
}`;
    Alert.alert('BibTeX', bibtex, [
      { text: 'Көшіру', onPress: () => Share.share({ message: bibtex }) },
      { text: 'OK' },
    ]);
  };

  const exportAsDublinCore = () => {
    if (!publication) return;
    const creators = publication.authors.join('; ');
    const dc = `
<dc:title>${publication.title}</dc:title>
<dc:creator>${creators}</dc:creator>
<dc:date>${publication.year}</dc:date>
<dc:identifier>${publication.doi || ''}</dc:identifier>
<dc:language>${publication.language || 'kk'}</dc:language>
<dc:description>${publication.abstract || ''}</dc:description>
    `.trim();
    Alert.alert('Dublin Core', dc, [
      { text: 'Көшіру', onPress: () => Share.share({ message: dc }) },
      { text: 'OK' },
    ]);
  };

  const exportAsXml = () => {
    if (!publication) return;
    const xml = `<?xml version="1.0" encoding="UTF-8"?>\n<publication>\n  <title>${publication.title}</title>\n  <authors>${publication.authors.join(', ')}</authors>\n  <year>${publication.year}</year>\n  <doi>${publication.doi || ''}</doi>\n  <language>${publication.language}</language>\n  <abstract>${publication.abstract || ''}</abstract>\n  <keywords>${publication.keywords?.join(', ') || ''}</keywords>\n</publication>`;
    Alert.alert('XML', xml, [
      { text: 'Көшіру', onPress: () => Share.share({ message: xml }) },
      { text: 'OK' },
    ]);
  };

  const renderTabs = () => (
    <View style={[styles.tabContainer, { borderBottomColor: colors.border }]}>
      <TouchableOpacity
        style={[styles.tab, activeTab === 'main' && { borderBottomColor: colors.tint, borderBottomWidth: 2 }]}
        onPress={() => setActiveTab('main')}>
        <Text style={[styles.tabText, { color: activeTab === 'main' ? colors.tint : colors.icon }]}>Негізгі</Text>
      </TouchableOpacity>
      <TouchableOpacity
        style={[styles.tab, activeTab === 'abstract' && { borderBottomColor: colors.tint, borderBottomWidth: 2 }]}
        onPress={() => setActiveTab('abstract')}>
        <Text style={[styles.tabText, { color: activeTab === 'abstract' ? colors.tint : colors.icon }]}>Аннотация</Text>
      </TouchableOpacity>
      <TouchableOpacity
        style={[styles.tab, activeTab === 'citations' && { borderBottomColor: colors.tint, borderBottomWidth: 2 }]}
        onPress={() => setActiveTab('citations')}>
        <Text style={[styles.tabText, { color: activeTab === 'citations' ? colors.tint : colors.icon }]}>Дәйексөздер</Text>
      </TouchableOpacity>
      {publication?.sections && publication.sections.length > 0 && (
        <TouchableOpacity
          style={[styles.tab, activeTab === 'sections' && { borderBottomColor: colors.tint, borderBottomWidth: 2 }]}
          onPress={() => setActiveTab('sections')}>
          <Text style={[styles.tabText, { color: activeTab === 'sections' ? colors.tint : colors.icon }]}>Бөлімдер</Text>
        </TouchableOpacity>
      )}
    </View>
  );

  const renderField = (iconName: IconSymbolName, label: string, value: string, copyValue?: string) => {
    const textToCopy = copyValue ?? value;
    return (
      <View style={styles.field}>
        <IconSymbol name={iconName} size={20} color={colors.icon} />
        <Text style={[styles.fieldLabel, { color: colors.icon }]}>{label}:</Text>
        <Text style={[styles.fieldValue, { color: colors.text }]} numberOfLines={2}>
          {value}
        </Text>
        <TouchableOpacity onPress={() => copyToClipboard(textToCopy, label)} style={styles.copyButton}>
          <IconSymbol name="doc.on.doc" size={20} color={colors.icon} />
        </TouchableOpacity>
      </View>
    );
  };

  const renderContent = () => {
    if (!publication) return null;

    switch (activeTab) {
      case 'main':
        return (
          <View style={[styles.contentCard, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}>
            {/* Полный заголовок – теперь в основной вкладке */}
            {renderField('doc.text.fill', 'Тақырып', publication.title)}
            {renderField('person.fill', 'Авторлар', publication.authors.join(', '))}
            {renderField('calendar', 'Жыл', publication.year.toString())}
            {publication.doi && renderField('link', 'DOI', publication.doi)}
            {publication.language && renderField(
              'doc.text.fill',
              'Тіл',
              publication.language === 'kk' ? 'Қазақша' : publication.language,
              publication.language
            )}
            {publication.keywords && publication.keywords.length > 0 && (
              <View style={styles.field}>
                <IconSymbol name="tag.fill" size={20} color={colors.icon} />
                <Text style={[styles.fieldLabel, { color: colors.icon }]}>Кілт сөздер:</Text>
                <View style={styles.keywordContainer}>
                  {publication.keywords.map((kw, idx) => (
                    <TouchableOpacity
                      key={idx}
                      style={[styles.keyword, { backgroundColor: colors.tint + '20' }]}
                      onPress={() => copyToClipboard(kw, 'Кілт сөз')}>
                      <Text style={[styles.keywordText, { color: colors.tint }]}>{kw}</Text>
                    </TouchableOpacity>
                  ))}
                </View>
              </View>
            )}
          </View>
        );
      case 'abstract':
        return (
          <View style={[styles.contentCard, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}>
            <View style={styles.field}>
              <IconSymbol name="doc.text.fill" size={20} color={colors.icon} />
              <Text style={[styles.fieldLabel, { color: colors.icon }]}>Аннотация:</Text>
              <TouchableOpacity onPress={() => copyToClipboard(publication.abstract || '', 'Аннотация')} style={styles.copyButton}>
                <IconSymbol name="doc.on.doc" size={20} color={colors.icon} />
              </TouchableOpacity>
            </View>
            <Text style={[styles.abstractText, { color: colors.text }]}>
              {publication.abstract || 'Аннотация жоқ'}
            </Text>
          </View>
        );
      case 'citations':
        return (
          <View style={[styles.contentCard, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}>
            <View style={styles.field}>
              <IconSymbol name="doc.text.fill" size={20} color={colors.icon} />
              <Text style={[styles.fieldLabel, { color: colors.icon }]}>Дәйексөздер саны:</Text>
              <Text style={[styles.fieldValue, { color: colors.text }]}>{publication.citationsCount || 0}</Text>
              <TouchableOpacity onPress={() => copyToClipboard((publication.citationsCount || 0).toString(), 'Дәйексөздер саны')} style={styles.copyButton}>
                <IconSymbol name="doc.on.doc" size={20} color={colors.icon} />
              </TouchableOpacity>
            </View>
            {publication.references && publication.references.length > 0 && (
              <View style={styles.referencesContainer}>
                <Text style={[styles.referencesTitle, { color: colors.text }]}>Әдебиеттер тізімі:</Text>
                {publication.references.map((ref, idx) => (
                  <TouchableOpacity key={idx} style={styles.referenceItem} onPress={() => copyToClipboard(ref, 'Дереккөз')}>
                    <Text style={[styles.referenceText, { color: colors.icon }]}>{idx + 1}. {ref}</Text>
                  </TouchableOpacity>
                ))}
              </View>
            )}
            {(!publication.references || publication.references.length === 0) && (
              <Text style={[styles.placeholderText, { color: colors.icon }]}>Қосымша ақпарат жоқ</Text>
            )}
          </View>
        );
      case 'sections':
        return (
          <View style={[styles.contentCard, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}>
            {publication.sections?.map((section, idx) => (
              <View key={idx} style={styles.sectionContainer}>
                <Text style={[styles.sectionTitle, { color: colors.text }]}>{section.title}</Text>
                <Text style={[styles.sectionContent, { color: colors.icon }]}>{section.content}</Text>
              </View>
            ))}
          </View>
        );
      default:
        return null;
    }
  };

  if (loading) {
    return (
      <View style={[styles.centerContainer, { backgroundColor: colors.background }]}>
        <ActivityIndicator size="large" color={colors.tint} />
        <Text style={[styles.loadingText, { color: colors.icon }]}>Жүктелуде...</Text>
      </View>
    );
  }

  if (!publication) {
    return (
      <View style={[styles.centerContainer, { backgroundColor: colors.background }]}>
        <IconSymbol name="exclamationmark.triangle.fill" size={60} color={colors.icon} />
        <Text style={[styles.errorText, { color: colors.text }]}>Жарияланым табылмады</Text>
        <TouchableOpacity style={[styles.backButton, { backgroundColor: colors.tint }]} onPress={() => router.back()}>
          <Text style={styles.backButtonText}>Артқа</Text>
        </TouchableOpacity>
      </View>
    );
  }

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={['top', 'left', 'right', 'bottom']}>
      <View style={[styles.container, { backgroundColor: colors.background }]}>
        <Animated.View style={[styles.header, { opacity: fadeAnim, transform: [{ translateY: slideAnim }] }]}>
          <TouchableOpacity onPress={() => router.back()} style={styles.backIcon}>
            <IconSymbol name="chevron.left" size={28} color={colors.tint} />
          </TouchableOpacity>
          <View style={styles.headerCenter}>
            <IconSymbol name={getFileIcon(publication.fileType)} size={22} color={colors.tint} />
            <Text 
              style={[styles.headerTitle, { color: colors.text }]} 
              numberOfLines={1} 
              ellipsizeMode="tail">
              {publication.title}
            </Text>
          </View>
          <View style={{ width: 40 }} />
        </Animated.View>

        <Animated.View style={[styles.exportContainer, { opacity: fadeAnim }]}>
          <TouchableOpacity style={[styles.exportButton, { backgroundColor: colors.tint }]} onPress={exportAsJSON}>
            <Text style={styles.exportButtonText}>JSON</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[styles.exportButton, { backgroundColor: colors.tint }]} onPress={exportAsBibTeX}>
            <Text style={styles.exportButtonText}>BibTeX</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[styles.exportButton, { backgroundColor: colors.tint }]} onPress={exportAsDublinCore}>
            <Text style={styles.exportButtonText}>Dublin Core</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[styles.exportButton, { backgroundColor: colors.tint }]} onPress={exportAsXml}>
            <Text style={styles.exportButtonText}>XML</Text>
          </TouchableOpacity>
        </Animated.View>

        <Animated.View style={{ opacity: fadeAnim }}>{renderTabs()}</Animated.View>

        <Animated.ScrollView
          style={[styles.scrollView, { opacity: fadeAnim }]}
          contentContainerStyle={styles.scrollContent}
          showsVerticalScrollIndicator={false}>
          {renderContent()}
        </Animated.ScrollView>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1 },
  centerContainer: { flex: 1, justifyContent: 'center', alignItems: 'center', padding: 20 },
  loadingText: { marginTop: 12, fontSize: 16 },
  errorText: { fontSize: 18, marginTop: 16, marginBottom: 24, textAlign: 'center' },
  backButton: { paddingHorizontal: 24, paddingVertical: 12, borderRadius: 16 },
  backButtonText: { color: '#fff', fontSize: 16, fontWeight: '700' },
  header: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    justifyContent: 'space-between',
    paddingHorizontal: 16,
    paddingTop: 20,
    paddingBottom: 10,
  },
  backIcon: { padding: 6, marginTop: 2 },
  headerCenter: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    flex: 1,
    paddingHorizontal: 12,
    gap: 8,
  },
  headerTitle: {
    fontSize: 16,
    fontWeight: '700',
    flex: 1,
    lineHeight: 22,
  },
  exportContainer: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
    paddingHorizontal: 16,
    marginBottom: 16,
    gap: 10,
  },
  exportButton: {
    paddingVertical: 10,
    paddingHorizontal: 14,
    borderRadius: 18,
    minWidth: 80,
    alignItems: 'center',
    justifyContent: 'center',
  },
  exportButtonText: { color: '#fff', fontSize: 13, fontWeight: '700' },
  tabContainer: {
    flexDirection: 'row',
    borderBottomWidth: 1,
    marginHorizontal: 16,
    borderRadius: 22,
    overflow: 'hidden',
  },
  tab: {
    flex: 1,
    paddingVertical: 14,
    alignItems: 'center',
  },
  tabText: { fontSize: 14, fontWeight: '700' },
  scrollView: { flex: 1 },
  scrollContent: { padding: 16, paddingTop: 8, paddingBottom: 30 },
  contentCard: {
    borderRadius: 20,
    padding: 18,
    borderWidth: 1,
    marginBottom: 18,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 10 },
    shadowOpacity: 0.05,
    shadowRadius: 18,
    elevation: 3,
  },
  field: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 16,
    flexWrap: 'wrap',
  },
  fieldLabel: {
    fontSize: 15,
    fontWeight: '700',
    marginLeft: 8,
    marginRight: 8,
  },
  fieldValue: {
    fontSize: 15,
    flex: 1,
    lineHeight: 22,
  },
  copyButton: {
    padding: 6,
    marginLeft: 8,
  },
  keywordContainer: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    flex: 1,
    marginTop: 10,
  },
  keyword: {
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 16,
    marginRight: 8,
    marginBottom: 8,
  },
  keywordText: { fontSize: 14, fontWeight: '600' },
  abstractText: { fontSize: 15, lineHeight: 24, marginTop: 10 },
  referencesContainer: {
    marginTop: 18,
    borderTopWidth: 1,
    borderTopColor: '#E2E8F0',
    paddingTop: 16,
  },
  referencesTitle: {
    fontSize: 16,
    fontWeight: '700',
    marginBottom: 10,
  },
  referenceItem: {
    marginBottom: 12,
    padding: 12,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: '#E2E8F0',
  },
  referenceText: {
    fontSize: 14,
    lineHeight: 22,
  },
  sectionContainer: {
    marginBottom: 20,
    paddingBottom: 12,
    borderBottomWidth: 1,
    borderBottomColor: '#E2E8F0',
  },
  sectionTitle: {
    fontSize: 18,
    fontWeight: '700',
    marginBottom: 8,
  },
  sectionContent: {
    fontSize: 15,
    lineHeight: 22,
  },
  placeholderText: { fontSize: 14, fontStyle: 'italic', textAlign: 'center', marginTop: 20, lineHeight: 20 },
});