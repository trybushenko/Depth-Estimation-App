import { act, renderHook } from '@testing-library/react';
import axios from 'axios';
import { useDepthGPT } from './useDepthGPT';
import { useDepthPrediction } from './useDepthPrediction';

jest.mock('axios', () => ({ post: jest.fn() }));
jest.mock('browser-image-compression', () => async (file: File) => file);

const post = axios.post as jest.Mock;
const image = new File(['mock'], 'sample.png', { type: 'image/png' });

beforeEach(() => {
  post.mockReset();
});

test('sends an image as multipart and reads the depth map', async () => {
  post.mockResolvedValueOnce({ data: { depth_map: 'png-data' } });
  const { result } = renderHook(useDepthPrediction);
  await act(async () => { await result.current.predictDepthFromFile(image); });
  const [url, form] = post.mock.calls[0];
  expect(url).toBe('/predict');
  expect(form.get('file')).toBe(image);
  expect(result.current.depthMap).toBe('png-data');
  expect(result.current.loading).toBe(false);
  expect(result.current.error).toBeNull();
});

test('sends the prompt and image together and displays the model answer', async () => {
  post.mockResolvedValueOnce({
    data: { depth_map: 'depth', rgb_image: 'rgb', lvlm_response: 'The chair' },
  });
  const { result } = renderHook(useDepthGPT);
  await act(async () => {
    await result.current.sendDepthGPTRequest(image, 'What is closest?');
  });
  const [url, form] = post.mock.calls[0];
  expect(url).toBe('/depthgpt');
  expect(form.get('file')).toBe(image);
  expect(form.get('prompt')).toBe('What is closest?');
  expect(result.current.chatHistory).toEqual([
    { text: 'What is closest?', isUser: true },
    { text: 'The chair', isUser: false },
  ]);
  expect(result.current.depthMap).toBe('depth');
  expect(result.current.rgbImage).toBe('rgb');
  expect(result.current.loading).toBe(false);
});

test('converts FastAPI validation details to a displayable error and allows retry', async () => {
  const consoleError = jest.spyOn(console, 'error').mockImplementation(() => {});
  try {
    post.mockRejectedValueOnce({ response: { data: { detail: [{ msg: 'bad input' }] } } });
    const { result } = renderHook(useDepthGPT);
    await act(async () => {
      await result.current.sendDepthGPTRequest(image, 'Question');
    });
    expect(typeof result.current.error).toBe('string');
    expect(result.current.loading).toBe(false);
    post.mockResolvedValueOnce({
      data: { depth_map: 'depth', rgb_image: 'rgb', lvlm_response: 'Answer' },
    });
    await act(async () => {
      await result.current.sendDepthGPTRequest(image, 'Question');
    });
    expect(result.current.error).toBeNull();
    expect(result.current.lvlmResponse).toBe('Answer');
  } finally {
    consoleError.mockRestore();
  }
});
