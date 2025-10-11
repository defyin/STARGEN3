/**
 * TextToSpeechButton.tsx - React组件定义
 * 功能：React组件定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架
 */

import { useState, useRef } from 'react'; // React核心库
import { getBaseURL } from '../api/client';
import Speaker from '../assets/speaker.svg?react';
import Stopspeech from '../assets/stopspeech.svg?react';
import LoadingIcon from '../assets/Loading.svg?react'; // Add a loading icon SVG here

// React组件：处理UI渲染和用户交互
export default function SpeakButton({
  text,
  colorLight,
  colorDark,
}: {
  text: string;
  colorLight?: string;
  colorDark?: string;
}) {
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isSpeakHovered, setIsSpeakHovered] = useState(false);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const handleSpeakClick = async () => {
    const apiHost = getBaseURL();
    if (isSpeaking) {
      // Stop audio if it's currently playing
      audioRef.current?.pause();
      audioRef.current = null;
      setIsSpeaking(false);
      return;
    }

    try {
      // Set loading state and initiate TTS request
      setIsLoading(true);

      const response = await fetch(apiHost + '/api/tts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text }),
      });

      const data = await response.json();

      if (data.success && data.audio_base64) {
        // Create and play the audio
        const audio = new Audio(`data:audio/mp3;base64,${data.audio_base64}`);
        audioRef.current = audio;

        audio.play().then(() => {
          setIsSpeaking(true);
          setIsLoading(false);

          // Reset when audio ends
          audio.onended = () => {
            setIsSpeaking(false);
            audioRef.current = null;
          };
        });
      } else {
        console.error('Failed to retrieve audio.');
        setIsLoading(false);
      }
    } catch (error) {
      console.error('Error fetching audio from TTS endpoint', error);
      setIsLoading(false);
    }
  };

  return (
    <div
      className={`flex items-center justify-center rounded-full p-2 ${
        isSpeakHovered
          ? `dark:bg-purple-taupe bg-[#EEEEEE]`
          : `bg-[${colorLight ? colorLight : '#FFFFFF'}] dark:bg-[${colorDark ? colorDark : 'transparent'}]`
      }`}
    >
      {isLoading ? (
        <LoadingIcon className="animate-spin" />
      ) : isSpeaking ? (
        <Stopspeech
          className="cursor-pointer fill-none"
          onClick={handleSpeakClick}
          onMouseEnter={() => setIsSpeakHovered(true)}
          onMouseLeave={() => setIsSpeakHovered(false)}
        />
      ) : (
        <Speaker
          className="cursor-pointer fill-none"
          onClick={handleSpeakClick}
          onMouseEnter={() => setIsSpeakHovered(true)}
          onMouseLeave={() => setIsSpeakHovered(false)}
        />
      )}
    </div>
  );
}
