module.exports = function (api) {
  api.cache(true);
  return {
    presets: ['babel-preset-expo'], // стандартный пресет для Expo
    plugins: [
      // Необходим для работы react-native-reanimated
      'react-native-reanimated/plugin',
      // При необходимости можно добавить другие плагины:
      // 'babel-plugin-transform-remove-console', // для продакшена
    ],
  };
};