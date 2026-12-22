import React from 'react';
import { render } from '@testing-library/react';
import CameraStream from './CameraStream';

jest.mock('react-webcam', () => {
  const React = jest.requireActual('react');
  return class MockCamera extends React.Component {
    getScreenshot() {
      return 'data:image/png;base64,AA==';
    }
    render() {
      return null;
    }
  };
});

test('pauses camera submissions while loading and stops entirely on unmount', () => {
  jest.useFakeTimers();
  try {
    const predict = jest.fn().mockResolvedValue(undefined);
    const camera = (loading: boolean) => (
      <CameraStream predictDepthFromFile={predict} loading={loading} error={null} />
    );
    const { rerender, unmount } = render(camera(false));
    jest.advanceTimersByTime(1000);
    expect(predict).toHaveBeenCalledTimes(1);
    expect(predict).toHaveBeenCalledWith(expect.any(File));

    rerender(camera(true));
    jest.advanceTimersByTime(5000);
    expect(predict).toHaveBeenCalledTimes(1);

    rerender(camera(false));
    jest.advanceTimersByTime(1000);
    expect(predict).toHaveBeenCalledTimes(2);
    unmount();
    jest.advanceTimersByTime(5000);
    expect(predict).toHaveBeenCalledTimes(2);
  } finally {
    jest.useRealTimers();
  }
});
