<?php

/**
 * Tests for the lptime-scoped duplicate suppression in
 * Application_Model_Block::getListofFilesMeetCriteria — covers anchoring
 * relative dates to $showStartTime and excluding in-pass picks and
 * scheduled cc_schedule rows that will still air inside [threshold, slot).
 *
 * @internal
 *
 * @coversNothing
 */
class BlockLptimeDbTest extends Zend_Test_PHPUnit_DatabaseTestCase
{
    private $_connectionMock;

    public function setUp(): void
    {
        TestHelper::installTestDatabase();
        TestHelper::setupZendBootstrap();
        parent::setUp();
    }

    public function getConnection()
    {
        if ($this->_connectionMock == null) {
            $config = TestHelper::getDbZendConfig();
            $connection = Zend_Db::factory('pdo_pgsql', $config);
            $this->_connectionMock = $this->createZendDbConnection(
                $connection,
                'airtimeunittests'
            );
            Zend_Db_Table_Abstract::setDefaultAdapter($connection);
        }

        return $this->_connectionMock;
    }

    public function getDataSet()
    {
        return new PHPUnit_Extensions_Database_DataSet_YamlDataSet(
            __DIR__ . '/datasets/seed_block_lptime.yml'
        );
    }

    private function buildBlock(array $criteria): Application_Model_Block
    {
        $block = new Application_Model_Block();
        $block->saveSmartBlockCriteria($criteria);

        return $block;
    }

    private static function slotStart(): DateTime
    {
        return new DateTime('2024-01-10 12:00:00', new DateTimeZone('UTC'));
    }

    /**
     * @return int[]
     */
    private static function extractIds(array $files): array
    {
        $ids = array_map('intval', array_column($files, 'id'));
        sort($ids);

        return $ids;
    }

    private static function scheduleFile104(int $playoutStatus, ?DateTime $start = null): void
    {
        $start = $start ?? new DateTime('2024-01-10 11:30:00', new DateTimeZone('UTC'));
        $end = clone $start;
        $end->modify('+1 minute');

        $sched = new CcSchedule();
        $sched->setDbStarts($start->format('Y-m-d H:i:s'))
            ->setDbEnds($end->format('Y-m-d H:i:s'))
            ->setDbFileId(104)
            ->setDbCueIn('00:00:00')
            ->setDbCueOut('00:01:00')
            ->setDbClipLength('00:01:00')
            ->setDbInstanceId(1)
            ->setDbPlayoutStatus($playoutStatus)
            ->setDbBroadcasted(0)
            ->setDbPosition(0)
            ->save();
    }

    /**
     * lptime BEFORE "1 hour ago" must anchor to $showStartTime, not wallclock now.
     * With slot = 2024-01-10 12:00 UTC the threshold is 11:00 UTC — file 102
     * (lptime 11:30) sits inside the excluded window and must be dropped;
     * the other three (old / NULL / 10:30) must remain eligible.
     */
    public function testLptimeBeforeAnchorsToShowStartTime(): void
    {
        TestHelper::loginUser();

        $block = $this->buildBlock(BlockModelData::getCriteriaLptimeBefore1Hour());
        $files = $block->getListOfFilesUnderLimit(null, self::slotStart());

        $this->assertEquals([101, 103, 104], self::extractIds($files));
    }

    /**
     * In-pass picks whose computed slot is inside [threshold, slot) must be
     * filtered out as if they were already in cc_schedule.
     */
    public function testInPassPicksWithinWindowAreExcluded(): void
    {
        TestHelper::loginUser();

        $block = $this->buildBlock(BlockModelData::getCriteriaLptimeBefore1Hour());

        $inPassPicks = [
            [
                'id' => 101,
                'slot' => new DateTime('2024-01-10 11:30:00', new DateTimeZone('UTC')),
            ],
        ];
        $files = $block->getListOfFilesUnderLimit(null, self::slotStart(), $inPassPicks);

        $this->assertEquals([103, 104], self::extractIds($files));
    }

    /**
     * In-pass picks whose slot falls outside [threshold, slot) must NOT be
     * filtered: too-old picks (before threshold) and picks at/after the slot
     * boundary are out of scope for duplicate prevention against this slot.
     */
    public function testInPassPicksOutsideWindowAreKept(): void
    {
        TestHelper::loginUser();

        $block = $this->buildBlock(BlockModelData::getCriteriaLptimeBefore1Hour());

        $inPassPicks = [
            // before threshold (11:00) — out of scope
            [
                'id' => 101,
                'slot' => new DateTime('2024-01-10 10:00:00', new DateTimeZone('UTC')),
            ],
            // at slot boundary (window is half-open) — out of scope
            [
                'id' => 103,
                'slot' => new DateTime('2024-01-10 12:00:00', new DateTimeZone('UTC')),
            ],
        ];
        $files = $block->getListOfFilesUnderLimit(null, self::slotStart(), $inPassPicks);

        $this->assertEquals([101, 103, 104], self::extractIds($files));
    }

    /**
     * cc_schedule rows whose starts fall in [threshold, slot) with an active
     * playout_status must be excluded from the candidate set, even though
     * they haven't aired yet (and so haven't updated cc_files.lptime).
     */
    public function testScheduledRowsWithinWindowAreExcluded(): void
    {
        TestHelper::loginUser();

        // Seeded relative to the test clock: population runs shortly
        // before airtime, so the live window is always in the future.
        $slot = new DateTime('+2 hours', new DateTimeZone('UTC'));
        self::scheduleFile104(1, new DateTime('+90 minutes', new DateTimeZone('UTC')));

        $block = $this->buildBlock(BlockModelData::getCriteriaLptimeBefore1Hour());
        $files = $block->getListOfFilesUnderLimit(null, $slot);

        // file 102's fixed 2024 lptime passes the slot-anchored predicate
        // here; the exclusion under test is file 104 via its scheduled row.
        $this->assertEquals([101, 102, 103], self::extractIds($files));
    }

    /**
     * cc_schedule rows whose starts fall in the window but whose
     * playout_status is -1 (cancelled / filler) must NOT be excluded.
     */
    public function testCancelledScheduledRowsAreNotExcluded(): void
    {
        TestHelper::loginUser();

        $slot = new DateTime('+2 hours', new DateTimeZone('UTC'));
        self::scheduleFile104(-1, new DateTime('+90 minutes', new DateTimeZone('UTC')));

        $block = $this->buildBlock(BlockModelData::getCriteriaLptimeBefore1Hour());
        $files = $block->getListOfFilesUnderLimit(null, $slot);

        $this->assertEquals([101, 102, 103, 104], self::extractIds($files));
    }

    /**
     * Finished cc_schedule rows must not suppress: lptime owns history,
     * and rows that were scheduled but never played (operator skips,
     * cancelled takes) linger in the table indefinitely — counting them
     * lets dead rows suppress their files forever and made the exclusion
     * re-read already-played history on every evaluation.
     */
    public function testFinishedScheduledRowsDoNotSuppress(): void
    {
        TestHelper::loginUser();

        self::scheduleFile104(1); // fixed 2024 dates: long finished

        $block = $this->buildBlock(BlockModelData::getCriteriaLptimeBefore1Hour());
        $files = $block->getListOfFilesUnderLimit(null, self::slotStart());

        $this->assertEquals([101, 103, 104], self::extractIds($files));
    }

    /**
     * Without an lptime BEFORE criterion the in-pass / cc_schedule
     * suppression must not kick in — the gate is the lptime criterion,
     * not the presence of $inPassPicks.
     */
    public function testInPassPicksIgnoredWithoutLptimeCriterion(): void
    {
        TestHelper::loginUser();

        $block = $this->buildBlock(BlockModelData::getCriteriaLabelOnly());

        $inPassPicks = [
            [
                'id' => 101,
                'slot' => new DateTime('2024-01-10 11:30:00', new DateTimeZone('UTC')),
            ],
            [
                'id' => 102,
                'slot' => new DateTime('2024-01-10 11:45:00', new DateTimeZone('UTC')),
            ],
        ];
        $files = $block->getListOfFilesUnderLimit(null, self::slotStart(), $inPassPicks);

        $this->assertEquals([101, 102, 103, 104], self::extractIds($files));
    }
}
