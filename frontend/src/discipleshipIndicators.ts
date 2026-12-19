export interface IndicatorDef {
  key: string;
  label: string;
  definition?: string;
}

export interface IndicatorGroup {
  title: string;
  indicators: IndicatorDef[];
}

export interface NarrativeDef {
  key: string;
  label: string;
  hint: string;
  sensitiveWarning?: string;
}

export const MANDATORY_GROUPS: IndicatorGroup[] = [
  {
    title: 'Evangelism and outreach',
    indicators: [
      {
        key: 'people_reached',
        label: 'Number of people reached',
        definition:
          'Unique individuals directly engaged through outreach contact this month (e.g., personal conversations, home visits, community outreach, or literature distribution), even if a full Gospel presentation did not take place.',
      },
      {
        key: 'heard_gospel',
        label: 'Number of people who heard the Gospel',
        definition:
          'Unique individuals to whom the core Gospel message was clearly explained or preached this month (personal sharing, outreach preaching, or evangelistic Bible study). They may also be counted in "Number of people reached"; count each person once per month.',
      },
      { key: 'decisions_follow_christ', label: 'Number of people who made decisions to follow Christ' },
      { key: 'referred_follow_up', label: 'Number of people referred for follow-up' },
    ],
  },
  {
    title: 'Follow-up and integration',
    indicators: [
      { key: 'people_followed_up', label: 'Number of people followed up' },
      { key: 'successfully_contacted', label: 'Number of people successfully contacted' },
      { key: 'connected_local_church', label: 'Number of people connected to a local church' },
    ],
  },
  {
    title: 'Discipleship activities',
    indicators: [
      { key: 'enrolled_discipleship', label: 'Number of people enrolled in discipleship' },
      { key: 'active_disciples', label: 'Number of active disciples' },
      { key: 'discipleship_sessions', label: 'Number of discipleship sessions conducted' },
      { key: 'individual_mentoring', label: 'Number of individual mentoring sessions' },
      { key: 'group_bible_study', label: 'Number of group Bible study sessions' },
    ],
  },
  {
    title: 'Service and leadership',
    indicators: [
      { key: 'ministry_activities', label: 'Number of disciples participating in ministry activities' },
      { key: 'leadership_training', label: 'Number receiving leadership training' },
    ],
  },
];

export const OPTIONAL_GROUPS: IndicatorGroup[] = [
  {
    title: 'Evangelism and outreach',
    indicators: [
      { key: 'further_engagement', label: 'Number of people who expressed interest in further engagement' },
    ],
  },
  {
    title: 'Follow-up and integration',
    indicators: [
      { key: 'new_believers_attending', label: 'Number of new believers attending church' },
      { key: 'inactive_people', label: 'Number of people who stopped responding or became inactive' },
    ],
  },
  {
    title: 'Discipleship activities',
    indicators: [
      { key: 'foundational_lessons', label: 'Number of participants completing foundational discipleship lessons' },
    ],
  },
  {
    title: 'Spiritual growth and development',
    indicators: [
      { key: 'biblical_understanding', label: 'Number of disciples demonstrating improved biblical understanding' },
      { key: 'prayer_bible_habits', label: 'Number developing consistent prayer and Bible-reading habits' },
      { key: 'christian_character', label: 'Number demonstrating growth in Christian character' },
      { key: 'church_fellowship', label: 'Number actively participating in church fellowship' },
      { key: 'readiness_service', label: 'Number showing readiness for Christian service' },
    ],
  },
  {
    title: 'Service and leadership development',
    indicators: [
      { key: 'ministry_responsibilities', label: 'Number taking up ministry responsibilities' },
      { key: 'mentored_leadership', label: 'Number being mentored for leadership' },
    ],
  },
  {
    title: 'Multiplication',
    indicators: [
      { key: 'discipling_others', label: 'Number of disciples actively discipling others' },
      { key: 'multiplication_new_disciples', label: 'Number of new disciples emerging through multiplication' },
      { key: 'groups_established', label: 'Number of discipleship groups established or led by trained disciples' },
    ],
  },
];

export const NARRATIVE_INDICATORS: NarrativeDef[] = [
  {
    key: 'testimonies',
    label: 'Significant testimonies of spiritual transformation',
    hint: 'Share notable stories of changed lives and spiritual growth.',
  },
  {
    key: 'challenges',
    label: 'Challenges affecting discipleship and spiritual growth',
    hint: 'Explain difficulties encountered and factors affecting progress.',
  },
  {
    key: 'pastoral_support',
    label: 'Disciples requiring special attention or pastoral support',
    hint: 'Describe situations requiring additional follow-up or intervention.',
    sensitiveWarning: 'Do not include confidential identifying information. Protect the privacy of people described.',
  },
  {
    key: 'next_month_plans',
    label: 'Plans and priorities for the next month',
    hint: 'Outline intended discipleship activities and areas requiring attention.',
  },
];

export const ALL_MANDATORY_KEYS = MANDATORY_GROUPS.flatMap(g => g.indicators.map(i => i.key));
export const ALL_OPTIONAL_KEYS = OPTIONAL_GROUPS.flatMap(g => g.indicators.map(i => i.key));
export const ALL_NARRATIVE_KEYS = NARRATIVE_INDICATORS.map(n => n.key);

export const getCurrentYearMonth = (): string => {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  return `${year}-${month}`;
};

export const formatReportingPeriod = (period: string): string => {
  const match = /^(\d{4})-(\d{2})$/.exec(period);
  if (!match) return period;
  const year = Number(match[1]);
  const monthIndex = Number(match[2]) - 1;
  const date = new Date(year, monthIndex, 1);
  return date.toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
};
