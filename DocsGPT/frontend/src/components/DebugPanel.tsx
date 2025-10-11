import { useState } from 'react';
import { useSelector } from 'react-redux';
import { getBaseURL } from '../api/client';
import { selectToken, selectUser } from '../preferences/preferenceSlice';

export default function DebugPanel() {
  const token = useSelector(selectToken);
  const user = useSelector(selectUser);
  const [isVisible, setIsVisible] = useState(false);

  const testAPI = async () => {
    try {
      const apiHost = getBaseURL();
      const response = await fetch(`${apiHost}/api/config`, {
        headers: {
          Authorization: token ? `Bearer ${token}` : '',
        },
      });
      const data = await response.json();
      console.log('API Test Result:', { status: response.status, data });
      alert(`API Test: ${response.status} - ${JSON.stringify(data)}`);
    } catch (error) {
      console.error('API Test Error:', error);
      alert(`API Test Error: ${error}`);
    }
  };

  const testUploadAPI = async () => {
    try {
      const apiHost = getBaseURL();
      const formData = new FormData();
      formData.append('user', 'admin');
      formData.append('name', 'test-upload');

      const testFile = new File(['test content'], 'test.txt', {
        type: 'text/plain',
      });
      formData.append('file', testFile);

      const response = await fetch(`${apiHost}/api/upload`, {
        method: 'POST',
        headers: {
          Authorization: token ? `Bearer ${token}` : '',
        },
        body: formData,
      });

      const data = await response.json();
      console.log('Upload Test Result:', { status: response.status, data });
      alert(`Upload Test: ${response.status} - ${JSON.stringify(data)}`);
    } catch (error) {
      console.error('Upload Test Error:', error);
      alert(`Upload Test Error: ${error}`);
    }
  };

  return (
    <div className="fixed right-4 bottom-4 z-40">
      {!isVisible && (
        <button
          onClick={() => setIsVisible(true)}
          className="rounded-full bg-blue-500 p-3 text-white shadow-lg transition hover:bg-blue-600"
          title="显示Token调试信息"
        >
          🔍
        </button>
      )}

      {isVisible && (
        <div className="max-w-md rounded-lg bg-white p-4 shadow-lg dark:bg-gray-800">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-bold text-gray-800 dark:text-white">
              🔍 Token Debug
            </h3>
            <button
              onClick={() => setIsVisible(false)}
              className="rounded text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
              title="关闭调试面板"
            >
              ✕
            </button>
          </div>

          <div className="mb-2 text-xs">
            <div className="text-gray-600 dark:text-gray-300">
              <strong>Token:</strong>{' '}
              {token ? `${token.substring(0, 20)}...` : 'null'}
            </div>
            <div className="text-gray-600 dark:text-gray-300">
              <strong>User:</strong> {user ? user.username : 'null'}
            </div>
            <div className="text-gray-600 dark:text-gray-300">
              <strong>LocalStorage:</strong>{' '}
              {localStorage.getItem('authToken') ? 'exists' : 'null'}
            </div>
          </div>

          <div className="flex gap-2">
            <button
              onClick={testAPI}
              className="rounded bg-blue-500 px-3 py-1 text-xs text-white hover:bg-blue-600"
            >
              Test API
            </button>
            <button
              onClick={testUploadAPI}
              className="rounded bg-green-500 px-3 py-1 text-xs text-white hover:bg-green-600"
            >
              Test Upload
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
