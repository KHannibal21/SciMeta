const { getDefaultConfig } = require("expo/metro-config");

const config = getDefaultConfig(__dirname);

// ============================================================================
// ПОДДЕРЖКА ФАЙЛОВ МОДЕЛЕЙ
// ============================================================================
// Разрешаем Metro обрабатывать ONNX, JSON, TXT файлы из assets
config.resolver.assetExts = [
  ...config.resolver.assetExts,
  "onnx", // ONNX модели (главное!)
  "bin", // бинарные файлы моделей
  "txt", // vocab.txt для токенизаторов
];

// ============================================================================
// ИСКЛЮЧАЕМ BUILD ПАПКИ (убирает ENOENT ошибки)
// ============================================================================
config.resolver.blockList = [
  /node_modules\/.*\/build\/.*/,
  /node_modules\/.*\/\.gradle\/.*/,
  /android\/app\/build\/.*/,
  /android\/build\/.*/,
  /\.git\/.*/,
];

// ============================================================================
// ПОДДЕРЖКА БОЛЬШИХ ФАЙЛОВ (модели ML весят много)
// ============================================================================
config.server = {
  ...config.server,
  enhanceMiddleware: (middleware) => {
    return (req, res, next) => {
      res.setHeader("Access-Control-Allow-Origin", "*");
      return middleware(req, res, next);
    };
  },
};

// ============================================================================
// ОПТИМИЗАЦИЯ БАЙНДА (для ML моделей)
// ============================================================================
config.transformer = {
  ...config.transformer,
  minifierConfig: {
    ...config.transformer?.minifierConfig,
    keep_classnames: true,
    keep_fnames: true,
  },
};

module.exports = config;
