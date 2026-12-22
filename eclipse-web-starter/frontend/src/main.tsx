// CESIUM_SINGLE_VIEWER_LIFECYCLE_V6
// Cesium owns an imperative WebGL context and several asynchronous GPU resources.
// Do not replay its Viewer setup/cleanup in React's development StrictMode cycle.
import ReactDOM from 'react-dom/client';
import App from './App';
import 'cesium/Build/Cesium/Widgets/widgets.css';
import './style.css';

ReactDOM.createRoot(document.getElementById('root')!).render(<App />);
