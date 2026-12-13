import { eventKindInfo, resultText } from './event-kind';
import { event } from './explore-testing';

describe('eventKindInfo', () => {
  it('knows thoughts, tools and refused calls', () => {
    expect(eventKindInfo('thought')).toMatchObject({
      label: 'Thought',
      thought: true,
      danger: false,
    });
    expect(eventKindInfo('look')).toMatchObject({ label: 'Look', thought: false, danger: false });
    expect(eventKindInfo('sweep').label).toBe('Sweep');
    expect(eventKindInfo('zoom').label).toBe('Zoom');
    expect(eventKindInfo('look_from').label).toBe('Look from another panorama');
    expect(eventKindInfo('answer_checklist').label).toBe('Answer checklist');
    expect(eventKindInfo('tool_error')).toMatchObject({ label: 'Refused call', danger: true });
  });

  it('marks a failed call as danger and passes unknown kinds through', () => {
    expect(eventKindInfo('look', 'no panorama').danger).toBe(true);
    expect(eventKindInfo('some_new_tool')).toEqual({
      label: 'some new tool',
      icon: 'unknown',
      thought: false,
      danger: false,
    });
  });
});

describe('resultText', () => {
  it('returns the result text, as is for strings and as JSON otherwise', () => {
    expect(resultText(event(1, { raw: { request: {}, response: 'full\ntext' } }))).toBe(
      'full\ntext',
    );
    expect(resultText(event(1, { raw: { request: {}, response: { a: 1 } } }))).toBe(
      '{\n  "a": 1\n}',
    );
    expect(resultText(event(1, { raw: { request: {}, response: null } }))).toBe('');
  });
});
