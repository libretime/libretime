<?php

use PhpAmqpLib\Exception\AMQPExceptionInterface;

/**
 * @internal
 *
 * @coversNothing
 */
class CcFilesDbTest extends PHPUnit_Framework_TestCase
{
    /** @var array the RabbitMQ config to restore after the test */
    private $rabbitmqConfig;

    public function setUp(): void
    {
        TestHelper::installTestDatabase();
        TestHelper::setupZendBootstrap();
        parent::setUp();

        // Nothing listens on this port, so sending the analyzer message fails
        $this->rabbitmqConfig = self::setRabbitMqConfig(['host' => '127.0.0.1', 'port' => 1]);
    }

    public function tearDown(): void
    {
        self::setRabbitMqConfig($this->rabbitmqConfig);
        parent::tearDown();
    }

    /**
     * @param array<string, int|string> $values
     *
     * @return array the previous RabbitMQ config
     */
    private static function setRabbitMqConfig(array $values): array
    {
        $property = new ReflectionProperty(Config::class, 'legacy_values');
        $config = $property->getValue();
        $previous = $config['rabbitmq'];
        $config['rabbitmq'] = array_merge($previous, $values);
        $property->setValue(null, $config);

        return $previous;
    }

    public function testUploadFailingAfterMoveRemovesFileFromOrganize(): void
    {
        $tempFilePath = tempnam(sys_get_temp_dir(), 'upload');
        file_put_contents($tempFilePath, 'not really audio');

        $error = null;

        try {
            CcFiles::createFromUpload([
                'file' => [
                    'name' => 'failed-upload.mp3',
                    'tmp_name' => $tempFilePath,
                ],
            ]);
        } catch (Exception $e) {
            $error = $e;
        }

        $this->assertInstanceOf(AMQPExceptionInterface::class, $error);

        $file = CcFilesQuery::create()->findOneByDbTrackTitle('failed-upload.mp3');
        $this->assertNotNull($file);
        $this->assertEquals(CcFiles::IMPORT_STATUS_FAILED, $file->getDbImportStatus());

        $this->assertFileNotExists($tempFilePath);
        $this->assertFileNotExists(Application_Common_OsPath::join(
            Config::getStoragePath(),
            'organize',
            $file->getDbId() . '-failed-upload.mp3'
        ));
    }
}
