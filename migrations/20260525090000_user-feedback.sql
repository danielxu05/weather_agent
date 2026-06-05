CREATE TABLE IF NOT EXISTS user_feedback (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  feedback_type TEXT NOT NULL DEFAULT 'general',
  message TEXT NOT NULL,
  email TEXT,
  rating INTEGER CHECK (rating IS NULL OR (rating >= 1 AND rating <= 5)),
  location TEXT,
  activity_type TEXT,
  requested_time TEXT,
  window_hours INTEGER,
  page_url TEXT,
  user_agent TEXT,
  created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_user_feedback_created_at
ON user_feedback (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_user_feedback_type
ON user_feedback (feedback_type);

CREATE INDEX IF NOT EXISTS idx_user_feedback_activity_type
ON user_feedback (activity_type);

ALTER TABLE public.user_feedback ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_feedback FORCE ROW LEVEL SECURITY;
